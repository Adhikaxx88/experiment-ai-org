import unittest

from executor.quality import BudgetStop, Candidate, Evaluation, QualityChecks, run_quality


class ExecutionBudgetTests(unittest.TestCase):
    def test_first_execution_refusal_has_no_artifact_or_failure(self):
        def propose(*args):
            raise BudgetStop

        result = run_quality("small", None, propose, QualityChecks(*(None,) * 4), None)
        self.assertEqual(result.status, "stopped_budget")
        self.assertIsNone(result.candidate)
        self.assertEqual(result.failures, ())

    def test_execution_refusal_on_retry_retains_previous_candidate_and_failure(self):
        previous = Candidate("patch", "summary")
        calls = []

        def propose(tier, attempt, feedback):
            calls.append((tier, attempt, feedback))
            if attempt == 2:
                raise BudgetStop
            return previous

        def passed(candidate):
            return None

        checks = QualityChecks(passed, passed, passed, passed)
        result = run_quality(
            "small", "rubric", propose, checks,
            lambda *args: Evaluation("needs_revision", None, "receipt"),
        )
        self.assertEqual(result.status, "stopped_budget")
        self.assertIs(result.candidate, previous)
        self.assertEqual(result.failures, ("needs_revision",))
        self.assertEqual(calls, [("small", 1, None), ("small", 2, "needs_revision")])
