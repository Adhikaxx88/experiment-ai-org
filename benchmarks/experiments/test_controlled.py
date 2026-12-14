import copy
import json
from pathlib import Path
import unittest

from benchmarks.experiments.controlled import analyze, interval, schedule


class ControlledTest(unittest.TestCase):
    def setUp(self):
        self.design = json.loads(Path(__file__).with_name("design.json").read_text())
        self.lock = schedule(self.design)

    def test_lock_and_no_results(self):
        self.assertEqual(self.lock,schedule(self.design))
        self.assertEqual(len(self.lock["trials"]),60)
        self.assertEqual(analyze(self.lock,[])["observed"],0)
        changed = copy.deepcopy(self.lock)
        changed["trials"][0]["quota"] += 1
        with self.assertRaises(ValueError):
            analyze(changed,[])

    def test_paired_difference(self):
        obs = []
        for t in self.lock["trials"]:
            if t["benchmark"]!="CRM-Agent-Bench" or t["configuration_id"] not in ("C","D"):
                continue
            obs.append(dict(lock_sha256=self.lock["lock_sha256"], metadata=dict(t,evidence=["test-reference"]),
                            executed_controls=t, execution_receipt="test-receipt",execution_status="completed",
                            native_result=dict(validity="VALID",native_success=t["configuration_id"]=="D")))
        report = analyze(self.lock,obs)
        comparison, = report["comparisons"]
        self.assertEqual(comparison["matched_pairs"],3)
        self.assertEqual(comparison["mean_difference"],1)
        self.assertIsNone(comparison["bootstrap_95"])
        with self.assertRaises(ValueError):
            analyze(self.lock,obs+obs)
        obs[0]["executed_controls"] = {}
        with self.assertRaises(ValueError):
            analyze(self.lock,obs)
