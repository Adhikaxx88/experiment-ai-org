"""Worker-side checks that do not need Docker or an account."""

import http.client
import socket
import tempfile
from pathlib import Path
from http.server import ThreadingHTTPServer
from threading import Thread
import unittest
from unittest.mock import patch

from scripts.check_t01 import check_host_ports, port_map, validate_sources
from scripts.init_env import HOST_KEYS, PORT_KEYS, ROOT, initialize, template
from scripts.verify_docs import checklist_errors
from worker import service


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), service.HealthHandler)
        thread = Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def get(self, path):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        self.addCleanup(connection.close)
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read()

    @patch.dict("os.environ", BROKER_ADDRESS="test-broker:12345")
    @patch.object(service, "ready")
    def test_broker_outage_and_recovery(self, ready):
        ready.side_effect = [False, True]
        self.assertEqual(self.get("/health"), (200, b'{"status":"ok"}'))
        ready.assert_not_called()
        self.assertEqual(self.get("/ready")[0], 503)
        ready.assert_called_once_with("test-broker:12345")
        self.assertEqual(self.get("/ready"), (200, b'{"status":"ok"}'))

    def test_no_execution_routes(self):
        self.assertEqual(self.get("/runs")[0], 404)

    @patch.object(http.client, "HTTPConnection")
    def test_probe_rejects_failure_or_invalid_json(self, connection):
        client = connection.return_value
        response = client.getresponse.return_value
        for status, body in [(503, b'{"status":"ok"}'), (200, b"invalid"), (200, b"{}")]:
            response.status = status
            response.read.return_value = body
            self.assertFalse(service.ready("test-broker:12345"))
        client.request.side_effect = TimeoutError()
        self.assertFalse(service.ready("test-broker:12345"))
        self.assertEqual(client.close.call_count, 4)


class ConfigurationTests(unittest.TestCase):
    def test_clean_checkout_preserves_port_registry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.example").write_bytes((ROOT / ".env.example").read_bytes())
            initialize(root)
            env = dict(line.split("=", 1) for line in (root / ".env").read_text().splitlines())
            for key, value in template(root).items():
                if key not in {"POSTGRES_PASSWORD", "NUSA_POSTGRES_PASSWORD"}:
                    self.assertEqual(env[key], value)

    def test_old_environment_is_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.example").write_bytes((ROOT / ".env.example").read_bytes())
            original = b"# preserve formatting\r\nNUSA_PROJECT_REPO_ROOT=/existing\r\n"
            (root / ".env").write_bytes(original)
            with self.assertRaises(FileExistsError):
                initialize(root)
            self.assertEqual((root / ".env").read_bytes(), original)

    def test_duplicate_and_invalid_internal_ports_are_rejected(self):
        defaults = template(ROOT)
        services = {name: {"environment": {
            "PGPORT" if name == "postgres" else "PORT": defaults[key]
        }} for name, key in PORT_KEYS.items()}
        self.assertEqual(len(port_map(services)), len(PORT_KEYS))
        for bad in ["0", "-1", "65536", "not-a-port", defaults[PORT_KEYS["web"]]]:
            services["worker"]["environment"]["PORT"] = bad
            with self.assertRaises(RuntimeError):
                port_map(services)

    def test_host_collision_detected_before_start(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            port = busy.getsockname()[1]
            services = {name: {"ports": [{"published": str(port)}]} for name in HOST_KEYS}
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                check_host_ports(services)


class ManualChecklistTests(unittest.TestCase):
    header = "| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status |"
    row = "| T01 | T01-M01 | Startup | Run | Healthy | | PENDING MANUAL VERIFICATION |"

    def test_unique_id_and_scenario_per_task(self):
        for duplicate in (self.row.replace("Startup", "Reload"), self.row.replace("M01", "M02")):
            self.assertTrue(list(checklist_errors("\n".join([self.header, self.row, duplicate]))))
        self.assertFalse(list(checklist_errors("\n".join([self.header, self.row, self.row.replace("T01", "T02")]))))

    def test_completed_checks_need_evidence_and_pending_checks_stay_empty(self):
        pending = self.header + "\n" + self.row
        complete = pending.replace("PENDING MANUAL VERIFICATION", "PASS")
        self.assertFalse(list(checklist_errors(pending)))
        self.assertTrue(list(checklist_errors(complete)))
        self.assertTrue(list(checklist_errors(pending.replace("| |", "| OK |"))))
        self.assertFalse(list(checklist_errors(complete.replace("| |", "| OK |"))))


class DevelopmentMountTests(unittest.TestCase):
    def setUp(self):
        self.source = {"type": "bind", "source": str(ROOT / "worker/service.py"),
                       "target": "/app/worker/service.py", "read_only": True}
        self.worker = {"volumes": [self.source], "build": {"target": "worker-dev"}}

    def test_source_is_opt_in(self):
        validate_sources("worker", self.worker, dev=True)
        with self.assertRaises(RuntimeError):
            validate_sources("worker", self.worker, dev=False)
        with self.assertRaises(RuntimeError):
            validate_sources("worker", {"build": {"target": "worker-dev"}}, dev=False)

    def test_forbid_broad_or_writable_worker_mounts(self):
        for override in [{"source": str(ROOT)}, {"source": str(ROOT / ".env")},
                         {"source": str(ROOT / "worker")}, {"source": "/var/run/docker.sock"},
                         {"read_only": False}, {"target": "/etc"}, {"type": "volume"},
                         {"bind": {"create_host_path": True}}]:
            with self.subTest(override=override), self.assertRaises(RuntimeError):
                validate_sources("worker", {**self.worker, "volumes": [self.source | override]}, dev=True)

    def test_extra_mount_is_rejected(self):
        self.worker["volumes"].append({"type": "bind", "source": "/", "target": "/host"})
        with self.assertRaises(RuntimeError):
            validate_sources("worker", self.worker, dev=True)

    def test_broker_cannot_mount_another_command(self):
        broker = {"build": {"target": "dev"}, "volumes": [
            {"type": "bind", "source": str(ROOT / "services" / path),
             "target": "/src/" + path, "read_only": True}
            for path in ("cmd/broker", "internal/health")
        ]}
        validate_sources("broker", broker, dev=True)
        broker["volumes"][0]["source"] = str(ROOT / "services/cmd/api")
        with self.assertRaises(RuntimeError):
            validate_sources("broker", broker, dev=True)
