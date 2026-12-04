"""T18 fixture output routing checks."""

import unittest

from kb.web_fixture import finish


class WebFixtureTests(unittest.TestCase):
    def test_only_pass_queues_and_every_terminal_case_keeps_branch(self):
        for outcome, stopped, status, cost in (
            ("pass", False, "passed", "0.0025"),
            ("fail", False, "failed", "0.0015"),
            ("manual", True, "stopped", "0.0005"),
        ):
            with self.subTest(outcome=outcome):
                result = finish({"outcome": outcome, "branch": "fixture/test", "status": "running"},
                                stopped=stopped)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["cost_usd"], cost)
                self.assertEqual(result["branch"], "fixture/test")
                self.assertEqual(result["queued"], outcome == "pass")
                self.assertTrue(result["summary"])

    def test_only_running_manual_case_can_stop(self):
        for outcome, state, stopped in (
            ("pass", "running", True), ("manual", "passed", True),
            ("manual", "running", False),
        ):
            with self.subTest(outcome=outcome, state=state), self.assertRaises(ValueError):
                finish({"outcome": outcome, "status": state}, stopped=stopped)
