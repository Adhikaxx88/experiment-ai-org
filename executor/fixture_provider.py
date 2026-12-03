"""Local OpenAI-compatible provider behind the fixture's LiteLLM proxy."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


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
        if self.path != "/v1/chat/completions" or model not in RESPONSES:
            self.send_error(400, "Unexpected fixture route")
            return
        self.send_json({
            "id": f"chatcmpl-{model}",
            "object": "chat.completion",
            "created": 0,
            "model": model,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(RESPONSES[model])},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Provider).serve_forever()
