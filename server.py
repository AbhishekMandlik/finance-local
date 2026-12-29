"""Local browser demo. Serve with the project venv on Apple silicon."""
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import execute, parse
from routing_v2 import Selector, route as route_question

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(ROOT / ".cache"))
PORT = int(os.environ.get("FINANCE_PORT", "8775"))
ADAPTER = ROOT / "candidate-adapters"
ROUTER = os.environ.get("FINANCE_ROUTER", "parser")
NON_MONTHLY = re.compile(r"\b(?:per week|every week|per day|every day|per quarter|every quarter|fortnightly|biweekly)\b", re.I)
LOCK = threading.Lock()
router = None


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
        else:
            self.send_error(404)

    def do_POST(self):
        global router
        host = self.headers.get("Host")
        if (self.path not in ("/api/sip", "/api/ask", "/api/confirm")
                or host not in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
                or self.headers.get("Origin") not in {None, f"http://{host}"}):
            self.deliver(403, {"error": "This endpoint accepts localhost requests only."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request size or format.")
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/sip":
                route = parse(json.dumps({**payload, "action": "sip"}))
            elif self.path == "/api/confirm":
                route = parse(json.dumps(payload))
            else:
                question = payload["question"]
                if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1200:
                    raise ValueError("Enter a question of up to 1,200 characters.")
                if NON_MONTHLY.search(question):
                    self.deliver(200, {"action": "outside", "message": "Please use a monthly SIP contribution."})
                    return
                with LOCK:
                    if ROUTER in ("base", "tuned") and router is None:
                        router = Selector(str(ADAPTER) if ROUTER == "tuned" else None)
                    route = route_question(question, router)
                if route["action"] == "sip":
                    parse(json.dumps(route))
                    self.deliver(200, {"action": "review", "proposed": route})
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
                self.deliver(200, {"action": "outside", "message": "This chat handles fixed monthly SIP projections in INR."})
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
