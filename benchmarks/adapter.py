"""Submit a benchmark trial through the same authenticated API used by the workspace."""
import hashlib
import http.client
import json
import uuid
from urllib.parse import urlsplit


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def submit(endpoint, token, case):
    url = urlsplit(endpoint)
    if url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
        raise ValueError("expected an API origin")
    if url.scheme == "https":
        connection = http.client.HTTPSConnection
    elif url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}:
        connection = http.client.HTTPConnection
    else:
        raise ValueError("remote API requires TLS")
    client = connection(url.hostname, url.port, timeout=15)
    try:
        client.request("POST", "/api/v1/runs", json.dumps(case).encode(), {
            "Content-Type": "application/json", "Authorization": "Bearer " + token,
            "Idempotency-Key": case["case_id"],
        })
        response = client.getresponse()
        if response.status != 202:
            raise RuntimeError(f"case submission returned HTTP {response.status}")
        return str(uuid.UUID(json.loads(response.read(65536))["run_id"]))
    finally:
        client.close()
