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



def integration_response(payload):
    if payload["role"] == "evaluator":
        return {"verdict": "satisfied"}
    goal = payload["goal"]
    nested_path = "src/calculator.py"
    calculator_path = nested_path if payload.get("allowed_files") == [nested_path] else "calculator.py"
    calculator_module = "src.calculator" if nested_path in payload.get("context", ()) else "calculator"
    operations = (
        "def add(a, b):\n    return a + b\n\n"
        "def subtract(a, b):\n    return a - b\n\n"
        "def multiply(a, b):\n    return a * b\n\n"
    )
    if goal == "Expose the four calculator operations":
        source = operations + "def divide(a, b):\n    return a / b if b else None\n"
        return {"summary": goal, "files": {calculator_path: source}}
    if goal == "Reject division by zero":
        source = operations + (
            "def divide(a, b):\n    if b == 0:\n"
            "        raise ZeroDivisionError('division by zero')\n    return a / b\n"
        )
        return {"summary": goal, "files": {calculator_path: source}}
    if goal == "Add passing calculator tests":
        source = (
            f"import unittest\nfrom {calculator_module} import add, subtract, multiply, divide\n\n"
            "class CalculatorTests(unittest.TestCase):\n"
            "    def test_operations(self):\n"
            "        self.assertEqual((add(6, 2), subtract(6, 2), multiply(6, 2), divide(6, 2)), (8, 4, 12, 3))\n"
            "    def test_zero(self):\n"
            "        with self.assertRaises(ZeroDivisionError):\n"
            "            divide(1, 0)\n"
        )
        return {"summary": goal, "files": {"test_calculator.py": source}}
    if goal == "Invalid fixture output":
        return {"summary": goal, "files": {"unexpected.py": "bad\n"}}
    return {}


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
        elif isinstance(message, str) and '"fixture": "calculator-t14"' in message:
            content = integration_response(json.loads(message))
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
