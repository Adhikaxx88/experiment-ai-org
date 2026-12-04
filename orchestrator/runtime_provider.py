"""T19 uses the reviewed KB provider with a deterministic admitted-call pause."""

from http.server import ThreadingHTTPServer
import json
from threading import Event

from kb.provider import Provider


class RuntimeProvider(Provider):
    entered = Event()
    released = Event()

    def do_GET(self):
        if self.path == "/entered":
            self.send_json(self.entered.is_set())
        elif self.path == "/release":
            self.released.set()
            self.send_json(True)
        else:
            super().do_GET()

    def send_json(self, payload):
        if getattr(self, "invalid_plan", False) and "choices" in payload:
            payload["choices"][0]["message"]["content"] = "{}"
        super().send_json(payload)

    def complete(self, request):
        payload = json.loads(request["messages"][-1]["content"])
        self.invalid_plan = payload.get("t19_invalid_plan", False)
        if payload.get("t19_hold"):
            self.entered.set()
            if not self.released.wait(12):
                self.send_error(504, "T19 fixture did not release the admitted call")
                return
        super().complete(request)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), RuntimeProvider).serve_forever()
