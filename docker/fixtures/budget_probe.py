import json
import os
import sys
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class FakeProvider(BaseHTTPRequestHandler):
    calls = []

    def send_json(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.send_json(self.calls)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append({"path": self.path, "max_tokens": request.get("max_tokens")})
        self.send_json({
            "id": "chatcmpl-fixture",
            "object": "chat.completion",
            "created": 0,
            "model": request["model"],
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": "fake provider reached"},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })


def proxy_request(path, key, payload=None):
    request = Request(
        f"http://127.0.0.1:4000{path}",
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def provider_calls():
    with urlopen("http://fake:8000/count", timeout=5) as response:
        return json.load(response)


def probe(spent):
    master_key = os.environ["LITELLM_MASTER_KEY"]
    status, created = proxy_request("/key/generate", master_key, {
        "models": ["budget-fixture"], "max_budget": 2, "spend": spent,
    })
    assert status == 200, (status, created)
    key = created["key"]
    request = Request(
        f"http://127.0.0.1:4000/key/info",
        headers={"Authorization": f"Bearer {key}"},
    )
    with urlopen(request, timeout=15) as response:
        initial = json.load(response)["info"]
    assert Decimal(str(initial["spend"])) == Decimal(str(spent)), initial["spend"]
    assert initial["max_budget"] == 2, initial["max_budget"]
    before = len(provider_calls())
    status, body = proxy_request("/v1/chat/completions", key, {
        "model": "budget-fixture",
        "messages": [{"role": "user", "content": "local fixture"}],
        "max_tokens": 100,
    })
    calls = provider_calls()[before:]
    print(f"spent={spent:.2f} cap=2.00 requested_hold=0.05 status={status} provider_calls={calls}")
    if spent == 1.98:
        print(body.get("error") or body["choices"][0]["message"])
        assert not calls, "Over-cap request reached the fake provider. Stop."
        assert status >= 400 and "budget" in str(body.get("error")).lower(), (status, body)
    else:
        assert status == 200 and len(calls) == 1, (status, calls)
        assert body["choices"][0]["message"]["content"] == "fake provider reached"


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        HTTPServer(("0.0.0.0", 8000), FakeProvider).serve_forever()
    else:
        probe(float(sys.argv[1]))
