import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class FakeProvider(BaseHTTPRequestHandler):
    calls = []
    release = Event()
    release.set()

    def send_json(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/pause":
            self.release.clear()
        elif self.path == "/release":
            self.release.set()
        self.send_json(self.calls)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append({"path": self.path, "max_tokens": request.get("max_tokens")})
        if not self.release.wait(timeout=12):
            self.send_error(503, "Fixture release timed out")
            return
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



def run_strict():
    probe(1.98)

    master_key = os.environ["LITELLM_MASTER_KEY"]
    status, created = proxy_request("/key/generate", master_key, {
        "models": ["budget-fixture"], "max_budget": 2, "spend": 1.95,
    })
    assert status == 200, status
    key = created["key"]

    def spend():
        status, payload = proxy_request("/key/info", key)
        assert status == 200, status
        assert payload["info"]["max_budget"] == 2
        return Decimal(str(payload["info"]["spend"]))

    def complete(tokens=100):
        return proxy_request("/v1/chat/completions", key, {
            "model": "budget-fixture",
            "messages": [{"role": "user", "content": "local fixture"}],
            "max_tokens": tokens,
        })

    initial = spend()
    assert initial == Decimal("1.95"), initial
    initial_calls = len(provider_calls())
    with urlopen("http://fake:8000/pause", timeout=5):
        pass
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(complete)
        try:
            deadline = monotonic() + 8
            while len(provider_calls()) == initial_calls and monotonic() < deadline:
                sleep(0.05)
            assert len(provider_calls()) == initial_calls + 1 and not first.done()
            denied, body = complete()
            outstanding_calls = len(provider_calls()) - initial_calls
            print(f"concurrent: before={initial} second_http={denied} calls_while_held={outstanding_calls}")
            print(f"concurrent rejection: {body.get('error')}")
            assert not first.done(), "First request settled before the second was refused"
            assert denied >= 400 and "budget" in str(body.get("error")).lower(), (denied, body)
            assert outstanding_calls == 1
        finally:
            with urlopen("http://fake:8000/release", timeout=5):
                pass
        admitted, body = first.result()
    assert admitted == 200 and body["usage"]["completion_tokens"] == 1, (admitted, body)
    print(f"concurrent: first_http={admitted} total_calls={len(provider_calls()) - initial_calls}")

    deadline = monotonic() + 90
    settled = spend()
    expected = Decimal("1.9505")
    while abs(settled - expected) > Decimal("0.00000001") and monotonic() < deadline:
        sleep(1)
        settled = spend()
    print(f"settlement: before={initial} after={settled} expected={expected}")
    assert abs(settled - expected) <= Decimal("0.00000001"), settled
    # USD 0.0495 fits only after the original USD 0.05 hold is released.
    status, body = complete(99)
    after_probe_calls = len(provider_calls()) - initial_calls
    print(f"released hold: followup_http={status} total_calls={after_probe_calls}")
    assert status == 200 and after_probe_calls == 2, (status, body)


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        ThreadingHTTPServer(("0.0.0.0", 8000), FakeProvider).serve_forever()
    elif sys.argv[1] == "strict":
        run_strict()
    else:
        probe(float(sys.argv[1]))
