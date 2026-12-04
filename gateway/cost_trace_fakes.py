"""Local provider and LangSmith fixtures for the synthetic cost case."""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4


def serve_provider():
    from budget_probe import FakeProvider

    class CostProvider(FakeProvider):
        def send_json(self, payload):
            if self.command == "POST":
                if os.environ["GATEWAY_DISTINCT_IDS"] == "1":
                    payload["id"] = f"chatcmpl-{uuid4().hex}"
                payload["usage"] = {
                    "prompt_tokens": 1, "completion_tokens": 60, "total_tokens": 61,
                }
            super().send_json(payload)

    ThreadingHTTPServer(("0.0.0.0", 8000), CostProvider).serve_forever()


class TraceReceiver(BaseHTTPRequestHandler):
    spans = []

    def send_json(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/runs":
            self.send_error(404)
            return
        self.spans.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_json({})

    def do_GET(self):
        if self.path != "/captured":
            self.send_error(404)
            return
        self.send_json(self.spans)


if __name__ == "__main__":
    if sys.argv[1] == "provider":
        serve_provider()
    else:
        ThreadingHTTPServer(("0.0.0.0", 8000), TraceReceiver).serve_forever()
