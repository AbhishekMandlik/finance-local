"""Local browser demo. Serve with the project venv on Apple silicon."""
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ambiguity_rules import OTHER, UNDECIDED
from bond_calculator import calculate_bond
from candidates import SIP, extract, required_guard
from engine import execute, parse
from finance_chat import FinanceChat, asks_for_explanation, projection_inputs
from routing_v2 import Selector, route as route_question
from stock_research import FIELDS as STOCK_FIELDS, analyze as analyze_stock, from_question

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(ROOT / ".cache"))
PORT = int(os.environ.get("FINANCE_PORT", "8775"))
ADAPTER = ROOT / "candidate-adapters"
ROUTER = os.environ.get("FINANCE_ROUTER", "parser")
NON_MONTHLY = re.compile(r"\b(?:per week|every week|per day|every day|per quarter|every quarter|fortnightly|biweekly)\b", re.I)
UNSET_CONTRIBUTION = re.compile(
    r"\b(?:mine is not set yet|can['’]t tell what my own monthly amount will be)\b", re.I
)
LOCK = threading.Lock()
router = None
chat = None


def explain(question, tool_only=False, check_tool=True):
    global chat
    with LOCK:
        candidates = projection_inputs(question) if check_tool else None
        if tool_only and candidates is None:
            return None
        if chat is None:
            chat = FinanceChat()
        projection = chat.try_projection(question, candidates) if candidates is not None else None
        if tool_only and projection is None:
            return None
        return chat.answer(question, projection)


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
        if (self.path not in ("/api/sip", "/api/ask", "/api/confirm", "/api/stock", "/api/bond")
                or host not in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
                or self.headers.get("Origin") not in {None, f"http://{host}"}):
            self.deliver(403, {"error": "This endpoint accepts localhost requests only."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request size or format.")
            payload = json.loads(self.rfile.read(size))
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
                metrics = from_question(question)
                if len(metrics) >= 2 and re.search(r"\b(?:stock|share|p/e|eps|roce|promoter)\b", question, re.I):
                    self.deliver(200, analyze_stock(metrics))
                    return
                if asks_for_explanation(question):
                    self.deliver(200, explain(question))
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
                    tool_answer = explain(question, tool_only=True)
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
                self.deliver(200, explain(question, check_tool=False))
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
