"""Reuse the T02 fake provider with distinct response IDs for spend accounting."""

from http.server import ThreadingHTTPServer
from uuid import uuid4

from budget_probe import FakeProvider


class WindowProvider(FakeProvider):
    def send_json(self, payload):
        if self.command == "POST":
            payload["id"] = f"chatcmpl-{uuid4().hex}"
        super().send_json(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), WindowProvider).serve_forever()
