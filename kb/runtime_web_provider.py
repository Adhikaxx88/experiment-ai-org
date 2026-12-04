"""Browser-specific switches around the pinned local T19 fake provider."""

import json
from http.server import ThreadingHTTPServer

from orchestrator.runtime_provider import RuntimeProvider


class BrowserProvider(RuntimeProvider):
    def do_GET(self):
        if self.path == "/reset":
            self.entered.clear()
            self.released.clear()
            self.send_json(True)
        else:
            super().do_GET()

    def complete(self, request):
        payload = json.loads(request["messages"][-1]["content"])
        self.combined_fail = (payload.get("t19_combined_fail")
                              and payload.get("goal") == "Reject division by zero")
        super().complete(request)

    def send_json(self, payload):
        if getattr(self, "combined_fail", False) and isinstance(payload, dict) and "choices" in payload:
            message = payload["choices"][0]["message"]
            content = json.loads(message["content"])
            path = "src/calculator.py"
            content["files"][path] = content["files"][path].replace("return a - b", "return a - b if a >= 0 else 0")
            message["content"] = json.dumps(content)
        super().send_json(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), BrowserProvider).serve_forever()
