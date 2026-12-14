import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from uuid import uuid4, uuid5


class WorkerEntryTest(unittest.TestCase):
    def test_approved_binding_through_cli_and_restart(self):
        run, receipt = uuid4(), str(uuid4())
        calls = []
        message = str(uuid4())
        child = str(uuid5(run,"review"))
        class Broker(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.server.test.assertEqual(self.path, "/internal/v1/actions")
                self.server.test.assertEqual(self.headers["Authorization"], "Bearer test-only")
                action = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append(action)
                output = {"state": "COMPLETED", "receipt_id": receipt}
                if action["tool"] == "case_planner":
                    output["output"] = json.dumps({"tasks": [{"key": "survey", "objective": "Survey the orchard",
                        "capability": "survey", "done_when": ["map available"], "depends_on": []}, {"key":"review","objective":"Review map","capability":"review","done_when":["checked"],"depends_on":["survey"]}]})
                if action["tool"] == "message.send":
                    output["output"] = message
                if action["tool"] == "message.ack":
                    output["output"] = json.dumps({"message_id":message,"sender":"inspector","receiver":"reviewer",
                        "task_id":child,"kind":"handoff","evidence_receipt":receipt,"expires_at":"2099-01-01T00:00:00Z"})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(output).encode())
        server = ThreadingHTTPServer(("127.0.0.1", 0), Broker)
        server.test = self
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        entry = {"versions": {}, "grant": str(uuid4()), "assertion_env": "NUSA_OFFLINE_TEST_ASSERTION"}
        binding = {"run_id": str(run), "agents": [{"actor": "inspector", "capabilities": ["survey"],
                   "model_alias": "small"}], "concurrency": 1,
                   "planning": {**entry, "action": {"tool": "case_planner", "run_id": str(run), "task_id": str(uuid4()), "idempotency_key": "plan"}},
                   "actions": {"inspector": {"survey": {**entry, "action": {"tool": "survey_tool"}}}}}
        binding["agents"].append({"actor":"reviewer","capabilities":["review"],"model_alias":"small"})
        binding["actions"]["reviewer"] = {"review":{**entry,"action":{"tool":"review_tool"}}}
        binding["handoffs"] = {"review":{"survey":{phase:{**entry,"action":{"tool":"message."+phase,
            "actor":actor,"run_id":str(run),"task_id":child}} for phase,actor in
            (("send","inspector"),("ack","reviewer"))}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "binding.json"
            path.write_text(json.dumps(binding))
            args = [sys.executable, "-B", "-m", "worker.orchestrator.control", "run", "--checkpoint",
                    str(Path(directory) / "checkpoint.db"), "--binding", str(path)]
            env = {**os.environ, "BROKER_ADDRESS": f"127.0.0.1:{server.server_port}",
                   "NUSA_OFFLINE_TEST_ASSERTION": "test-only", "LANGSMITH_TRACING": "false"}
            first = subprocess.check_output(args, env=env)
            self.assertEqual(first, subprocess.check_output(args, env=env))
            self.assertEqual([a["tool"] for a in calls], ["case_planner", "survey_tool", "message.send", "message.ack", "review_tool"])
            self.assertEqual(calls[1]["task_id"], str(uuid5(run, "survey")))
            self.assertEqual(json.loads(first)[-1][2], "SUCCEEDED")
