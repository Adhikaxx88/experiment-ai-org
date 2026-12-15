import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness.engine import SETUPS
from harness.journal import Journal

class W04Tests(unittest.TestCase):
    def test_setup_matrix_and_idempotent_rerun(self):
        expected = {"premium_only": True, "economy_only": False, "gate_all": True,
                    "gate_dependent": False, "gate_end": True, "gate_all_no_escalation": True}
        for setup in SETUPS:
            with self.subTest(setup=setup), tempfile.TemporaryDirectory() as d:
                args = [sys.executable, "-m", "harness.run", "--workflow", "W04", "--setup", setup,
                        "--k", "3", "--human-cost", "5", "--run-dir", d, "--offline", "--plant"]
                result = json.loads(subprocess.check_output(args))
                audit = Path(d, "audit.jsonl")
                self.assertTrue(Path(d, "graph.sqlite3").is_file())
                saved = audit.read_bytes()
                rows = [json.loads(x) for x in saved.splitlines()]
                self.assertEqual(expected[setup], result["reliable_without_c"])
                self.assertIsNone(result["provider_cost_usd"])
                completed = next(x for x in rows if x["kind"] == "completed")
                self.assertEqual(1617 if expected[setup] else 0, completed["outputs"]["S5"]["paid"])
                if setup == "gate_dependent":
                    votes = {r["id"].split(":")[0] for r in rows if r.get("role") == "verifier"}
                    self.assertEqual({"S1", "S2"}, votes)
                elif setup == "gate_all":
                    self.assertEqual("premium", result["roles"]["S3"])
                    row = next(r for r in rows if r["id"] == "S3:initial:a1:decision")
                    self.assertFalse(row["accepted"])
                    self.assertEqual(3, len(row["votes"]))
                elif setup == "gate_all_no_escalation":
                    self.assertEqual(1, result["exceptions"])
                    self.assertEqual(5, result["assumed_human_cost_usd"])
                elif setup == "gate_end":
                    self.assertEqual({"S3", "S4", "S5"}, {r["step"] for r in rows if r.get("phase") == "redo"})
                self.assertEqual(result, json.loads(subprocess.check_output(args)))
                self.assertEqual(saved, audit.read_bytes())

    def test_uncertain_agent_call_is_not_replayed(self):
        class Fail:
            calls = 0
            def call(self, role, payload, **_):
                self.calls += 1
                raise TimeoutError
        with tempfile.TemporaryDirectory() as d:
            agent = Fail()
            with self.assertRaises(TimeoutError):
                Journal(d, {"x": 1}).call(agent, "request", "economy", {})
            with self.assertRaises(RuntimeError):
                Journal(d, {"x": 1}).call(agent, "request", "economy", {})
            self.assertEqual(1, agent.calls)

    def test_fixture_live_rejected_before_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run([sys.executable, "-m", "harness.run", "--workflow", "W04",
                                "--setup", "gate_all", "--k", "3", "--human-cost", "5", "--run-dir", d,
                                "--live"], capture_output=True, text=True)
            self.assertNotEqual(0, p.returncode)
            self.assertIn("not eligible for live research", p.stderr)
