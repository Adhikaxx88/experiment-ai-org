import unittest

from merge.t15 import fixture


class MergeQueueTests(unittest.TestCase):
    def test_dependencies_and_independent_promotion_gates(self):
        with fixture() as repo:
            base = repo.git("rev-parse", "simulated-target")
            repo.seed_calculator()
            batch = repo.integrate()
            self.assertEqual(tuple(batch), ("A", "B", "C"))
            self.assertEqual([repo.git("show", "-s", "--format=%s", sha)
                              for sha in batch.values()], ["A", "B", "C"])
            self.assertIsNone(repo.tested)
            self.assertFalse(repo.promote(owner_approved=True))
            self.assertTrue(repo.combined_test())
            repo.add_pending("D")
            self.assertFalse(repo.promote(owner_approved=True))
            del repo.tasks["D"]
            self.assertFalse(repo.promote(owner_approved=False))
            self.assertEqual(repo.git("rev-parse", "simulated-target"), base)
            self.assertTrue(repo.promote(owner_approved=True))
            self.assertEqual(repo.git("rev-parse", "simulated-target"), batch["C"])
        self.assertFalse(repo.path.exists())

    def test_conflict_pass_rejoins_and_exhaustion_blocks_promotion(self):
        for resolves in (True, False):
            with self.subTest(resolves=resolves), fixture() as repo:
                repo.seed_calculator()
                repo.seed_conflict()
                batch = repo.integrate(resolver_passes=resolves)
                self.assertEqual(repo.conflict.path, "calculator.py")
                self.assertIn("raise ZeroDivisionError", repo.conflict.left)
                self.assertIn("round(a / b, 2)", repo.conflict.right)
                self.assertEqual(repo.conflict.left_check, repo.tasks["B"].task.done_when)
                self.assertEqual(repo.conflict.right_check, repo.tasks["D"].task.done_when)
                self.assertEqual(repo.attempts[:3], ["small", "small", "medium"])
                if resolves:
                    self.assertEqual(tuple(batch), ("A", "B", "C", "D"))
                    self.assertEqual(repo.resolution.status, "passed")
                    self.assertEqual(repo.resolution.checks,
                                     ("patch_scope", "build_lint", "done_when", "regression"))
                    self.assertTrue(repo.combined_test())
                    self.assertTrue(repo.promote(owner_approved=True))
                else:
                    self.assertEqual(repo.attempts, ["small", "small", "medium", "medium", "large", "large"])
                    self.assertEqual(tuple(batch), ("A", "B", "C"))
                    self.assertEqual(repo.resolution.status, "new_task")
                    self.assertEqual(repo.report, {"D": "unresolved conflict"})
                    self.assertTrue(repo.combined_test())
                    self.assertFalse(repo.promote(owner_approved=True))
                    self.assertEqual(repo.git("rev-parse", "simulated-target"), repo.base)


    def test_bisects_combined_regression_and_reports_blocked_dependents(self):
        with fixture() as repo:
            repo.seed_calculator(break_combined=True)
            batch = repo.integrate()
            self.assertEqual(tuple(batch), ("A", "B", "C"))
            self.assertFalse(repo.combined_test())
            self.assertFalse(repo.promote(owner_approved=True))
            survivors = repo.bisect_failure(batch)
            self.assertEqual(repo.bisect_checks, [("B", False), ("A", True)])
            self.assertEqual(repo.report, {"B": "combined regression", "C": "depends on B"})
            self.assertEqual(survivors, {"A": batch["A"]})
            self.assertTrue(repo.combined_test())
            for key in ("B", "C"):
                self.assertEqual(repo.git_result(
                    "merge-base", "--is-ancestor", batch[key], "integration",
                ).returncode, 1)
            self.assertFalse(repo.promote(owner_approved=True))
            self.assertEqual(repo.git("rev-parse", "simulated-target"), repo.base)
        self.assertFalse(repo.path.exists())
