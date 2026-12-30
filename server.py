"""Local browser demo. Serve with the project venv on Apple silicon."""
import json
import os
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cas_tracker
from ambiguity_rules import OTHER, UNDECIDED
from bond_calculator import calculate_bond
from candidates import SIP, TYPES, extract, required_guard
from engine import MODEL, execute, parse
from finance_chat import ADAPTER as ANSWER_ADAPTER
from finance_chat import FinanceChat, asks_for_explanation, projection_inputs, tracker_facts, unsupported_rupees
from routing_v2 import Selector, route as route_question
import sip_tracker
from stock_research import FIELDS as STOCK_FIELDS, analyze as analyze_stock, from_question

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(ROOT / ".cache"))
PORT = int(os.environ.get("FINANCE_PORT", "8775"))
ADAPTER = ROOT / "candidate-adapters"
CHAT_ENABLED = os.environ.get("FINANCE_CHAT_ENABLED", "1") == "1"
ROUTER = os.environ.get("FINANCE_ROUTER", "parser") if CHAT_ENABLED else "parser"
CHAT_MODEL = os.environ.get("FINANCE_CHAT_MODEL", MODEL)
CHAT_ADAPTER = ANSWER_ADAPTER if CHAT_MODEL == MODEL and os.environ.get("FINANCE_CHAT_TUNED", "0") == "1" else None
NON_MONTHLY = re.compile(r"\b(?:per week|every week|per day|every day|per quarter|every quarter|fortnightly|biweekly)\b", re.I)
UNSET_CONTRIBUTION = re.compile(
    r"\b(?:mine is not set yet|can['’]t tell what my own monthly amount will be)\b", re.I
)
LOCK = threading.Lock()
FEEDBACK_LOCK = threading.Lock()
FEEDBACK_PATH = ROOT / "artifacts" / "bad-answers.jsonl"


def save_feedback(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("turn"), dict):
        raise ValueError("Expected a feedback turn.")
    turn = payload["turn"]
    recent = payload.get("recent_chat")
    if (
        turn.get("endpoint") not in ("ask", "sip", "stock", "bond")
        or not isinstance(turn.get("request"), dict)
        or not isinstance(turn.get("steps"), list) or not 1 <= len(turn["steps"]) <= 4
        or not isinstance(turn.get("displayed_reply"), str)
        or not isinstance(recent, list) or len(recent) > 4
    ):
        raise ValueError("Invalid feedback.")
    record = {
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "recent_chat": recent, "turn": turn, "category": None,
        "settings": {"chat_model": CHAT_MODEL, "answer_adapter": CHAT_ADAPTER is not None, "sip_router": ROUTER},
    }
    with FEEDBACK_LOCK:
        FEEDBACK_PATH.parent.mkdir(exist_ok=True)
        with FEEDBACK_PATH.open("a", encoding="utf-8") as log:
            log.write(json.dumps(record, ensure_ascii=False) + "\n")

router = None
chat = None


def explain(question, tool_only=False, check_tool=True, recent_chat=()):
    global chat
    if not CHAT_ENABLED:
        return None if tool_only else {"action": "outside", "message": "Chat is disabled. The calculators and trackers are available."}
    with LOCK:
        candidates = projection_inputs(question) if check_tool else None
        if tool_only and candidates is None:
            return None
        if chat is None:
            chat = FinanceChat(adapter=CHAT_ADAPTER, model_id=CHAT_MODEL)
        projection = chat.try_projection(question, candidates) if candidates is not None else None
        if tool_only and projection is None:
            return None
        return chat.answer(question, projection, recent_chat=recent_chat)


TRACKER_QUESTION = re.compile(
    r"\b(?:how (?:are|is) my (?:sips?|mutual funds?|portfolio)|"
    r"(?:show|review|check|track|summarize) (?:me )?my (?:sips?|mutual funds?|portfolio)|"
    r"my (?:sip|portfolio) (?:performance|tracker|returns|xirr|holdings)|"
    r"(?:xirr|value|returns?|(?:simple )?gain) (?:of|on|for) my (?:sips?|mutual funds?|portfolio)|"
    r"(?:what(?:'s| is)|show) my (?:sip |portfolio )?(?:simple gain|gain in rupees))\b", re.I,
)


PROJECTION_REQUEST = re.compile(
    r"\b(?:calculate|project|estimate|how much|what could|what would)\b.*"
    r"\b(?:monthly|per month|every month|each month|sips?)\b", re.I,
)
NEW_TASK = re.compile(r"\b(?:new topic|unrelated|changing subjects?|switching (?:subjects?|topics?))\b", re.I)


def explicit_projection(question):
    """Use only a current projection clause, never old tracker figures."""
    candidates = extract(question)
    if any(sum(c["kind"] == kind for c in candidates) != 1 for kind in TYPES.values()):
        return None
    for clause in re.split(r"[.!?]\s+|[;\n]", question):
        if not PROJECTION_REQUEST.search(clause):
            continue
        if projection_inputs(clause) is None:
            continue
        route = route_question(clause + " SIP")
        if route["action"] == "sip":
            return route
    return None


def tracker_followup(question, recent_chat):
    if not recent_chat:
        return False
    previous = recent_chat[-1]
    if previous.get("action") != "sip_tracker" and not (
        "action" not in previous and (
            TRACKER_QUESTION.search(previous["question"])
            or sip_tracker.tracker_login_question(previous["question"])
            or sip_tracker.tracker_explanation(previous["question"])
        )
    ):
        return False
    if NEW_TASK.search(question) or PROJECTION_REQUEST.search(question):
        return False
    return not re.search(r"\b(?:stock|bond|loan|emi|mortgage|tax)\b", question, re.I)


def tracker_answer(question, recent_chat=()):
    global chat
    result = sip_tracker.report()
    explanation = sip_tracker.tracker_explanation(question, result)
    result.pop("transactions")
    if explanation:
        result["message"] = explanation
        result["explained_by_python"] = True
        return result
    if not result["schemes"]:
        result["message"] = "Add or import your SIP contributions in the tracker first."
        return result
    if not CHAT_ENABLED:
        result["message"] = "See the Python tracker figures below."
        return result
    try:
        with LOCK:
            if chat is None:
                chat = FinanceChat(adapter=CHAT_ADAPTER, model_id=CHAT_MODEL)
            reply = chat.explain_tracker(question, result, recent_chat)
            tool_text = json.dumps(tracker_facts(result), ensure_ascii=False)
            if unsupported_rupees(reply, tool_text, question):
                result["message"] = "See the Python tracker figures below."
                result["explanation_suppressed"] = True
            else:
                result["message"] = reply
                result["explained_by_model"] = True
    except (RuntimeError, OSError, ImportError, ValueError):
        result["message"] = "The tracker calculated the results. The local explanation is unavailable."
    return result


def handle_tracker(payload):
    if not isinstance(payload, dict):
        raise ValueError("Expected a tracker request.")
    operation = payload.get("operation")
    if operation == "demo":
        return sip_tracker.report(demo=True)
    if operation in ("view", "refresh"):
        return sip_tracker.report(refresh=operation == "refresh")
    if operation in ("add", "import"):
        rows = ([sip_tracker.transaction(payload.get("transaction"))] if operation == "add"
                else sip_tracker.parse_csv(payload.get("csv")))
        count = sip_tracker.record(rows)
        return {"saved": count, "duplicates": len(rows) - count}
    if operation == "delete":
        sip_tracker.delete_purchase(payload.get("id"))
        return {"deleted": True}
    raise ValueError("Unknown tracker operation.")


def amount_sources(question, amounts):
    position = 0
    for amount in amounts:
        start = question.find(amount["source"], position)
        position = start + len(amount["source"])
        preceding = re.split(r"[;!?]|\.\s+", question[:start])[-1]
        yield (preceding[-60:] + amount["source"]).strip()


def amount_review(question, candidates):
    if not SIP.search(question) or required_guard(question):
        return None
    amounts = [c for c in candidates if c["kind"] == "amount"]
    rates = [c for c in candidates if c["kind"] == "rate"]
    durations = [c for c in candidates if c["kind"] == "duration"]
    if (
        UNDECIDED.search(question)
        or UNSET_CONTRIBUTION.search(question)
        or (len(amounts) == 1 and OTHER.search(question))
    ):
        return {"action": "clarify", "message": "What monthly amount would you like to contribute?"}
    if len(amounts) > 1 and (len(rates) > 1 or len(durations) > 1):
        return {"action": "clarify", "message": "Please enter one complete SIP scenario at a time."}
    if len(amounts) != 2 or len(rates) != 1 or len(durations) != 1:
        return None
    choices = []
    for amount, source in zip(amounts, amount_sources(question, amounts)):
        proposed = {"action": "sip", "monthly": amount["value"],
                    "annual_return": rates[0]["value"], "months": durations[0]["value"]}
        parse(json.dumps(proposed))
        choices.append({"proposed": proposed, "source": source})
    if re.search(r"\bcompare\b", question, re.I):
        results = [execute(choice["proposed"]) for choice in choices]
        return {
            "action": "compare_sip",
            "scenarios": results,
            "projected_difference": round(abs(results[0]["projected_value"] - results[1]["projected_value"]), 2),
            "assumptions": results[0]["assumptions"],
            "reference": results[0]["reference"],
        }
    return {"action": "choose_amount", "choices": choices}


class Handler(BaseHTTPRequestHandler):
    def deliver(self, status, body, mime="application/json"):
        if mime == "application/json":
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.deliver(200, (ROOT / "index.html").read_bytes(), "text/html")
        elif self.path == "/api/stock-fields":
            self.deliver(200, STOCK_FIELDS)
        else:
            self.send_error(404)

    def do_POST(self):
        global router
        host = self.headers.get("Host")
        if (self.path not in ("/api/sip", "/api/ask", "/api/confirm", "/api/stock", "/api/bond", "/api/feedback", "/api/tracker", "/api/cas")
                or host not in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
                or self.headers.get("Origin") not in {None, f"http://{host}"}):
            self.deliver(403, {"error": "This endpoint accepts localhost requests only."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            limit = {"/api/feedback": 98_304, "/api/ask": 98_304, "/api/tracker": 1_048_576, "/api/cas": cas_tracker.MAX_REQUEST}.get(self.path, 8192)
            if not 0 < size <= limit or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request size or format.")
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/feedback":
                try:
                    save_feedback(payload)
                except OSError:
                    self.deliver(503, {"error": "Could not save feedback locally."})
                    return
                self.deliver(201, {"saved": True})
                return
            if self.path == "/api/cas":
                try:
                    self.deliver(200, cas_tracker.operation(payload))
                except ValueError as error:
                    self.deliver(422, {"error": str(error)})
                except (OSError, sip_tracker.sqlite3.Error):
                    self.deliver(503, {"error": "Could not access the local statement portfolio."})
                return
            if self.path == "/api/tracker":
                try:
                    self.deliver(200, handle_tracker(payload))
                except ValueError as error:
                    self.deliver(422, {"error": str(error)})
                except (OSError, sip_tracker.sqlite3.Error):
                    self.deliver(503, {"error": "The local tracker database is unavailable."})
                return
            if self.path == "/api/bond":
                if not isinstance(payload, dict):
                    raise ValueError("Expected bond parameters.")
                self.deliver(200, calculate_bond(payload))
                return
            if self.path == "/api/stock":
                self.deliver(200, analyze_stock(payload))
                return
            if self.path == "/api/sip":
                route = parse(json.dumps({**payload, "action": "sip"}))
            elif self.path == "/api/confirm":
                route = parse(json.dumps(payload))
            else:
                question = payload["question"]
                if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1200:
                    raise ValueError("Enter a question of up to 1,200 characters.")
                recent_chat = payload.get("recent_chat", [])
                if not isinstance(recent_chat, list) or len(recent_chat) > 4 or any(
                    not isinstance(turn, dict)
                    or not isinstance(turn.get("question"), str)
                    or not isinstance(turn.get("reply"), str)
                    or len(turn["question"]) > 1200 or len(turn["reply"]) > 2500
                    for turn in recent_chat
                ):
                    raise ValueError("Invalid recent chat.")
                if recent_chat and recent_chat[-1].get("action") == "sip_tracker":
                    projection = explicit_projection(question)
                    if projection is not None:
                        self.deliver(200, execute(projection))
                        return
                if (TRACKER_QUESTION.search(question) or sip_tracker.tracker_login_question(question)
                        or sip_tracker.tracker_explanation(question) or tracker_followup(question, recent_chat)):
                    self.deliver(200, tracker_answer(question, recent_chat))
                    return
                metrics = from_question(question)
                if len(metrics) >= 2 and re.search(r"\b(?:stock|share|p/e|eps|roce|promoter)\b", question, re.I):
                    self.deliver(200, analyze_stock(metrics))
                    return
                if asks_for_explanation(question):
                    self.deliver(200, explain(question, recent_chat=recent_chat))
                    return
                if NON_MONTHLY.search(question):
                    self.deliver(200, {"action": "outside", "message": "Please use a monthly SIP contribution."})
                    return
                candidates = extract(question)
                review = amount_review(question, candidates)
                if review:
                    self.deliver(200, review)
                    return
                try:
                    tool_answer = explain(question, tool_only=True, recent_chat=recent_chat)
                except (RuntimeError, OSError, ImportError, ValueError):
                    tool_answer = None
                if tool_answer:
                    self.deliver(200, tool_answer)
                    return
                with LOCK:
                    if ROUTER in ("base", "tuned") and router is None:
                        router = Selector(str(ADAPTER) if ROUTER == "tuned" else None)
                    route = route_question(question, router)
                if route["action"] == "sip":
                    parse(json.dumps(route))
                    amounts = [c for c in candidates if c["kind"] == "amount"]
                    source = next((phrase for amount, phrase in zip(amounts, amount_sources(question, amounts))
                                   if amount["value"] == route["monthly"]), None)
                    self.deliver(200, {"action": "review", "proposed": route, "source": source})
                    return
                if route["action"] == "clarify":
                    prompts = {
                        "monthly": "monthly contribution in INR",
                        "annual_return": "assumed annual return",
                        "months": "investment duration",
                    }
                    missing = ", ".join(prompts[key] for key in route["missing"])
                    self.deliver(200, {"action": "clarify", "message": f"Please specify one value for: {missing}."})
                    return
                self.deliver(200, explain(question, check_tool=False, recent_chat=recent_chat))
                return
            self.deliver(200, execute(route))
        except (ValueError, KeyError, TypeError):
            self.deliver(422, {"error": "Check the values you entered and try again."})
        except (RuntimeError, OSError, ImportError):
            self.deliver(503, {"error": "Local model unavailable. The calculator form is still available."})


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        print(f"Finance Local running at http://127.0.0.1:{PORT}", flush=True)
        server.serve_forever()
