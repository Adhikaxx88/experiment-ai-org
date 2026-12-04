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
