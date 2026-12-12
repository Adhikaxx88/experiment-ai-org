"""Exercise worker -> local HTTP dependency without a tracing account."""
from contextlib import redirect_stderr
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from threading import Thread
import unittest
from unittest.mock import patch

from worker import service, telemetry


class WorkerTelemetry(unittest.TestCase):
    def test_trace_and_redaction(self):
        seen = []

        class Broker(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("traceparent"))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')

            def log_message(self, *args):
                pass

        def serve(handler):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            return server.server_port

        worker, broker = serve(service.HealthHandler), serve(Broker)
        output = StringIO()
        trace = "a" * 32
        parent = "00-" + trace + "-" + "b" * 16 + "-01"
        with patch.dict("os.environ", {"BROKER_ADDRESS": f"127.0.0.1:{broker}"}, clear=True), redirect_stderr(output):
            for path, status in (("/ready", 200), ("/?token=private-token", 404)):
                conn = HTTPConnection("127.0.0.1", worker, timeout=5)
                conn.request("GET", path, headers={"traceparent": parent, "Authorization": "Bearer private-token"})
                result = conn.getresponse()
                self.assertEqual(result.status, status)
                if status == 200:
                    self.assertEqual(seen, [result.getheader("traceparent")])
                result.read()
                conn.close()
            # Wait for the handler threads to finish writing their local spans.
            self.doCleanups()
        self.assertNotIn("private-token", output.getvalue())
        records = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertCountEqual([r["status"] for r in records], [200, 404])
        for row in records:
            self.assertEqual(row["trace_id"], trace)
            self.assertEqual(row["parent_span_id"], "b"*16)
        self.assertNotEqual(seen[0], parent)

    def test_bad_parent_and_reset(self):
        with redirect_stderr(StringIO()) as logs:
            with telemetry.span("00-" + "0"*32 + "-" + "a"*16 + "-01"):
                self.assertNotIn("0"*32, telemetry.headers()["traceparent"])
            with telemetry.span("raw-password"):
                self.assertTrue(telemetry.headers())
        self.assertNotIn("raw-password", logs.getvalue())
        self.assertFalse(telemetry.headers())
