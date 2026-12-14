"""Infrastructure checks only. The worker has no public or business endpoint."""

import http.client
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


from worker import telemetry


def ready(address: str, timeout: float = 3) -> bool:
    connection = http.client.HTTPConnection(address, timeout=timeout)
    try:
        connection.request("GET", "/ready", headers=telemetry.headers())
        response = connection.getresponse()
        payload = response.read(1025)
        return response.status == 200 and len(payload) <= 1024 and json.loads(payload) == {"status": "ok"}
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


class HealthHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # BaseHTTPRequestHandler logs the raw request line, including query secrets.
        pass

    def do_GET(self) -> None:
        parents = self.headers.get_all("traceparent", [])
        with telemetry.span(parents[0] if len(parents) == 1 else "") as fields:
            fields["status"] = self._handle()

    def _handle(self) -> int:
        if self.path not in ("/health", "/ready"):
            self.send_error(404)
            return 404
        ok = self.path == "/health" or ready(os.environ["BROKER_ADDRESS"])
        body = b'{"status":"ok"}' if ok else b'{"detail":"Broker not ready"}'
        self.send_response(200 if ok else 503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("traceparent", telemetry.headers()["traceparent"])
        self.end_headers()
        self.wfile.write(body)
        return 200 if ok else 503


if __name__ == "__main__":
    # No inbound work in T01. Only the container's own health check connects.
    port = int(os.environ["PORT"])
    if sys.argv[1:] == ["probe"]:
        sys.exit(0 if ready(f"127.0.0.1:{port}", timeout=4) else 1)
    if not os.getenv("BROKER_ADDRESS"):
        sys.exit("BROKER_ADDRESS is required")
    with ThreadingHTTPServer(("127.0.0.1", port), HealthHandler) as server:
        server.serve_forever()
