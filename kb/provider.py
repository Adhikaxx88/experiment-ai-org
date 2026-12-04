"""Fake embeddings alongside the pinned calculator provider."""

from dataclasses import asdict
from http.server import ThreadingHTTPServer
import json
from uuid import uuid4

from executor.fixture_provider import Provider as CalculatorProvider, integration_response
from orchestrator.fixture import calculator_request


class Provider(CalculatorProvider):
    embeddings = []

    def do_GET(self):
        if self.path == "/embeddings":
            self.send_json(self.embeddings)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path not in ("/v1/chat/completions", "/v1/embeddings"):
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/chat/completions":
            self.complete(request)
        else:
            self.embed(request)

    def complete(self, request):
        payload = json.loads(request["messages"][-1]["content"])
        if payload["role"] == "planning":
            plan = calculator_request(nested=True)
            if payload["goal"] != plan.goal:
                self.send_error(400, "Expected the nested calculator planning request")
                return
            content = []
            for outcome, tier in zip(plan.outcomes, ("small", "small", "medium"), strict=True):
                draft = asdict(outcome)
                draft["outcome"] = draft.pop("key")
                draft["tier"] = tier
                if outcome.key == "C":
                    draft["rubric"] = payload["rubric"]
                content.append(draft)
        else:
            content = integration_response(payload)

        native_id = f"chatcmpl-{uuid4().hex}"
        self.calls.append({"native_id": native_id, "model": request["model"],
                           "max_tokens": request["max_tokens"], "payload": payload})
        self.send_json({
            "id": native_id, "object": "chat.completion", "created": 0,
            "model": request["model"],
            "choices": [{"index": 0, "message": {"role": "assistant",
                                                "content": json.dumps(content)},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    def embed(self, request):
        texts = request["input"]
        if request["model"] != "fixture-kb-embedding" or not all(
            isinstance(text, str) for text in texts
        ):
            self.send_error(400, "Unexpected fixture embedding model or input")
            return
        self.embeddings.append({"model": request["model"], "input": texts})
        self.send_json({
            "object": "list", "model": request["model"],
            "data": [
                {"object": "embedding", "index": index,
                 "embedding": [1, 0, 0] if "calculator" in text.lower() else [0, 1, 0]}
                for index, text in enumerate(texts)
            ],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Provider).serve_forever()
