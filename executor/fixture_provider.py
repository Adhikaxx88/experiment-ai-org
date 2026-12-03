"""Local OpenAI-compatible provider behind the fixture's LiteLLM proxy."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4


RESPONSES = {
    "fixture-calculator-small": {
        "source": "def add(left, right):\n    return left + right\n",
        "summary": "Implemented calculator addition.",
    },
    "fixture-calculator-medium": {
        "source": "def add(left, right):\n    return left + right + OFFSET\n",
        "summary": "Implemented addition using the parent offset.",
    },
    "fixture-calculator-large": {
        "source": "from bonus import BONUS\n\ndef add(left, right):\n    return left + right + OFFSET + BONUS\n",
        "summary": "Implemented addition using both passing parents.",
    },
}


def quality_response(model, message):
    payload = json.loads(message)
    if payload["purpose"] == "evaluate":
        if model != "fixture-grader-medium":
            raise ValueError("Evaluation must use the medium grader family")
        return {"verdict": payload["fixture_verdict"]}
    if model not in RESPONSES or model == "fixture-grader-medium":
        raise ValueError("Execution must use a calculator-family tier")
    source = {
        "build": "def add(:\n    return 0\n",
        "lint": "def add(left, right):\n\treturn left + right\n",
        "done_when": "def add(left, right):\n    return 0\n",
    }.get(payload["fault"], "def add(left, right):\n    return left + right\n")
    return {"source": source, "summary": "Implemented calculator addition."}



class Provider(BaseHTTPRequestHandler):
    calls = []

    def send_json(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/calls":
            self.send_json(self.calls)
        else:
            self.send_error(404)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = request["model"]
        self.calls.append({"model": model, "messages": request["messages"]})
        if self.path != "/v1/chat/completions":
            self.send_error(400, "Unexpected fixture route")
            return
        message = request["messages"][-1]["content"]
        if isinstance(message, str) and '"fixture": "calculator-t13"' in message:
            try:
                content = quality_response(model, message)
            except ValueError as error:
                self.send_error(400, str(error))
                return
        elif model in RESPONSES:
            content = RESPONSES[model]
        else:
            self.send_error(400, "Unknown model alias")
            return
        self.send_json({
            "id": f"chatcmpl-{uuid4().hex}",
            "object": "chat.completion",
            "created": 0,
            "model": model,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(content)},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Provider).serve_forever()
