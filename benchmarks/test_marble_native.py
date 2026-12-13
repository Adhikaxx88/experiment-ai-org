"""Offline compatibility tests against pinned upstream MARBLE. No model inference."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from benchmarks.marble_adapter import CASES, prepare, reset_trial, REVISION
from benchmarks.marble_judge import CODE, WORLD, evaluate, FILES


class NativeSmoke(unittest.TestCase):
    def test_official_cases_and_evaluator(self):
        checkout = os.environ["MARBLE_CHECKOUT"]
        project = "10000000-0000-4000-a000-000000000001"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in FILES:
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(subprocess.check_output(["git", "-C", checkout, "show", REVISION + ":" + name]))
            for key in CASES:
                with reset_trial(checkout, key, 42) as (workspace, members):
                    self.assertTrue(all((workspace / m / "profile.json").is_file() for m in members))
                    (workspace / "round-state").write_text("modified")
                    with reset_trial(checkout, key, 42) as (other, order):
                        self.assertEqual(order, members)
                        self.assertFalse((other / "round-state").exists())
                self.assertFalse(workspace.exists())
                config = {"max_requests": 8}
                identity, case = prepare(checkout, key, project, "owner-a", 42, config, 1)
                self.assertEqual(case, prepare(checkout, key, project, "owner-a", 42, config, 1)[1])
                other = prepare(checkout, key, project, "owner-a", 42, config, 2)[1]
                self.assertNotEqual(case["scope"]["resources"], other["scope"]["resources"])
                self.assertNotIn("evaluate_llm", json.dumps(case))
                scenario = key.split("-")[0]
                trace = dict(goal=case["goal"], result="synthetic offline artifact", token_usage=None,
                             rounds=[dict(summary="summary", profiles="profiles", tasks="tasks",
                                          results="results", communications="handoff")])
                answers = [{"rating": 2}, {"rating": 4}]
                if scenario == "coding":
                    answers.append({k: 3 for k in CODE})
                else:
                    answers += [{role: {k: 3 for k in WORLD}} for role in ("buyer", "seller")]
                replies = iter(answers)

                def fixture(prompt):
                    return json.dumps(next(replies)), "test-only-receipt"

                report = evaluate(root, scenario, trace, fixture)
                self.assertEqual(report["validity"], "VALID", report)
                self.assertEqual(report["native"]["task_score"], 3)
                self.assertEqual(report["native"]["coordination_score"], 3)
                self.assertIsNone(report["native"]["avg_token_usage"])
                malformed = evaluate(root, scenario, trace, lambda prompt: ("{}", "test-only-receipt"))
                self.assertEqual(malformed["validity"], "INVALID")
                self.assertIsNone(malformed["native"])


if __name__ == "__main__":
    unittest.main()
