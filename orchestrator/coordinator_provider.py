"""Scripted local provider overlay, using the pinned calculator responses."""

from dataclasses import asdict
from http.server import ThreadingHTTPServer
import json
from threading import Event
from uuid import uuid4

from executor.fixture_provider import Provider, integration_response
from orchestrator.fixture import CALCULATOR


class CoordinatorProvider(Provider):
    entered = Event()
    release = Event()

    def do_GET(self):
        if self.path == "/entered":
            self.send_json(self.entered.is_set())
        elif self.path == "/release":
            self.release.set()
            self.send_json(True)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        payload = json.loads(request["messages"][-1]["content"])
        native_id = f"chatcmpl-{uuid4().hex}"
        self.calls.append({"native_id": native_id, "model": request["model"],
                           "max_tokens": request["max_tokens"], "payload": payload})
        role = payload["role"]
        if role == "planning":
            assert payload["goal"] == CALCULATOR.goal
            content = []
            for outcome, tier in zip(CALCULATOR.outcomes, ("small", "small", "medium"), strict=True):
                draft = asdict(outcome)
                draft["outcome"] = draft.pop("key")
                draft["tier"] = tier
                if outcome.key == "C":
                    draft["rubric"] = payload["rubric"]
                content.append(draft)
        else:
            content = integration_response(payload)
            if (role == "execution" and payload.get("exercise_retry")
                    and payload["attempt_no"] <= 2):
                content = {}
        if payload.get("hold"):
            self.entered.set()
            if not self.release.wait(12):
                self.send_error(504, "fixture did not release hold")
                return
        self.send_json({
            "id": native_id, "object": "chat.completion", "created": 0,
            "model": request["model"],
            "choices": [{"index": 0, "message": {"role": "assistant",
                                                "content": json.dumps(content)},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), CoordinatorProvider).serve_forever()
