"""Loopback HTTP tests with the real handler and a stubbed CLI boundary."""

from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from gateway.codex_bridge import server


class SubscriptionGatewayTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.bridge = server.CodexBridge(Path(directory.name) / "auth", timeout=1)
        self.http = server.Server(("127.0.0.1", 0), "x" * 32, self.bridge)
        self.addCleanup(self.http.server_close)
        thread = threading.Thread(target=self.http.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.http.shutdown)
        # Block any actual login or model invocation even if validation regresses.
        stub = patch.object(self.bridge, "_run", return_value="ok")
        self.run_cli = stub.start()
        self.addCleanup(stub.stop)

    def request(self, payload=None, *, authenticated=True):
        connection = HTTPConnection(*self.http.server_address, timeout=3)
        try:
            headers = {"Content-Type": "application/json"}
            if authenticated:
                headers["Authorization"] = "Bearer " + self.http.token
            if payload is None:
                connection.request("GET", "/health")
            else:
                connection.request("POST", "/v1/responses", json.dumps(payload), headers)
            response = connection.getresponse()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_health_and_request_boundaries(self):
        self.assertEqual(self.request(), (200, {"status": "ok"}))
        self.assertEqual(self.request({"input": "a"}, authenticated=False),
                         (401, {"error": {"code": "unauthorized"}}))
        self.assertEqual(self.request({"input": "a", "extra": "x"}),
                         (400, {"error": {"code": "invalid_request"}}))
        self.run_cli.assert_not_called()

    def test_independent_text_requests(self):
        self.run_cli.side_effect = ["satu", "dua"]
        ids = set()
        for prompt, expected in [("a", "satu"), ("b", "dua")]:
            status, body = self.request({"input": prompt})
            self.assertEqual((status, body["status"], body["output_text"]),
                             (200, "completed", expected))
            self.run_cli.assert_called_with(prompt)
            ids.add(body["id"])
        self.assertEqual(len(ids), 2)

    def test_timeout_releases_slot_without_automatic_retry(self):
        self.run_cli.side_effect = [server.Problem(504, "codex_timeout"), "recovered"]
        self.assertEqual(self.request({"input": "first"}),
                         (504, {"error": {"code": "codex_timeout"}}))
        self.run_cli.assert_called_once_with("first")
        status, body = self.request({"input": "second"})
        self.assertEqual((status, body["output_text"]), (200, "recovered"))

    def test_busy_response_does_not_call_cli(self):
        with self.bridge.slots:
            self.assertEqual(self.request({"input": "hello"}),
                             (429, {"error": {"code": "gateway_busy"}}))
        self.run_cli.assert_not_called()
