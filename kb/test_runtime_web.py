"""T19 queue gating tests independent of Docker."""

from types import SimpleNamespace
import unittest

from kb.runtime_web import tested_commit


class RuntimeWebTests(unittest.TestCase):
    def test_requires_actual_pass_and_tested_commit_to_queue(self):
        valid = SimpleNamespace(combined_passed=True, tested_commit="sha")
        bad = SimpleNamespace(combined_passed=False, tested_commit="sha")
        for status, integrated, expected in (
            ("passed", valid, "sha"), ("passed", bad, None),
            ("passed", None, None), ("stopped", valid, None), ("failed", valid, None),
        ):
            with self.subTest(status=status, integrated=integrated):
                self.assertEqual(tested_commit(status, integrated), expected)
