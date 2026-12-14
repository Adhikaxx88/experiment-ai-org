import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from benchmarks.evaluation.records import coverage, record


class EvaluationTest(unittest.TestCase):
    def test_exports(self):
        inputs = {"MARBLE":{"native":{"task_score":3.5,"planning_scores":[2]}},
                  "CRM-Agent-Bench":{"native_success":False,"checks":{"state":False}},
                  "HANDBOOK.md":{"native_reward":0.5,"strict_pass":False},
                  "AgentDojo":{"benign_utility":True,"utility_under_attack":False,"targeted_asr":True}}
        plan, trials = [], []
        for benchmark, result in inputs.items():
            meta = dict(benchmark=benchmark, benchmark_version="fixture-v1", case_id="case", configuration_id="A",
                        trial_id="1", evidence=["test-receipt"])
            plan.extend([meta, dict(meta, trial_id="2")])
            trials.append(dict(metadata=meta, native_result=dict(result, validity="VALID")))
        plan.append(dict(plan[0], configuration_id="B"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/"input.json"
            source.write_text(json.dumps(dict(planned=plan,trials=trials)))
            subprocess.run([sys.executable,"-m","benchmarks.evaluation.records",str(source),tmp],check=True)
            report = json.loads((root/"evaluation.json").read_text())
            with (root/"evaluation.csv").open() as stream:
                csv_rows = list(csv.DictReader(stream))
            for row, exported, trial in zip(report["records"],csv_rows,trials,strict=True):
                self.assertEqual(json.loads(exported["native_result"]),trial["native_result"])
                self.assertEqual(row["native_result"],trial["native_result"])
                self.assertIsNone(row["violations"])
                self.assertIsNone(row["model_usage"])
            self.assertEqual([g["observed_fraction"] for g in report["coverage"]].count(0.5),4)
            self.assertTrue(any(g["valid_fraction_observed"] is None for g in report["coverage"]))

    def test_invalid_and_duplicate(self):
        meta = dict(benchmark="CRM-Agent-Bench", benchmark_version="1",case_id="case",configuration_id="D",
                    trial_id="1", evidence=["receipt"],violations=0)
        row = record(meta,dict(validity="INVALID",native_success=None,error="grader failed"))
        self.assertEqual(row["evaluator_errors"],["grader failed"])
        self.assertEqual(coverage([row],[meta])[0]["invalid"],1)
        with self.assertRaises(ValueError):
            coverage([row,row],[meta])
        with self.assertRaises(ValueError):
            record(meta,dict(validity="VALID",native_success=None))
