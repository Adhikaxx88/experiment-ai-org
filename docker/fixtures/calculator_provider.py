import json
from http.server import ThreadingHTTPServer

from budget_probe import FakeProvider


SOURCE = "def add(left: int, right: int) -> int:\n    return left + right\n"
RESPONSES = {
    "fixture-claude-opus-5-5": json.dumps({
        "goal": "Implement an importable add function.",
        "done_when": "import calculator.add and verify add(19, 23) == 42",
        "tier": "medium",
    }),
    "fixture-deepseek-v4-pro": SOURCE,
}


class CalculatorProvider(FakeProvider):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = request["model"]
        if self.path != "/v1/chat/completions" or model not in RESPONSES:
            self.send_error(400, "Unexpected fixture route")
            return
        self.calls.append({"path": self.path, "model": model})
        self.send_json({
            "id": f"chatcmpl-{model}", "object": "chat.completion", "created": 0, "model": model,
            "choices": [{
                "index": 0, "message": {"role": "assistant", "content": RESPONSES[model]},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), CalculatorProvider).serve_forever()
