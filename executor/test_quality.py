from decimal import Decimal
import unittest

from executor.quality import BudgetStop, Candidate, Evaluation, QualityChecks, run_quality


class QualityPolicyTests(unittest.TestCase):
    def run_case(self, *, fail=None, verdicts=(), rubric=None, budget=False):
        events = []
        pending = iter(verdicts)

        def propose(tier, attempt, feedback):
            events.append(("propose", tier, attempt, feedback))
            return Candidate("patch", "summary")

        def check(stage):
            def run(candidate):
                events.append(stage)
                return "bad output" if stage == fail else None
            return run

        def evaluate(candidate, rubric, tier, attempt, evaluation):
            events.append(("evaluate", candidate, rubric, tier, attempt, evaluation))
            if budget:
                raise BudgetStop
            return Evaluation(next(pending), Decimal("0.0005"), f"eval-{evaluation}")

        checks = QualityChecks(*(check(stage) for stage in (
            "patch_scope", "build_lint", "done_when", "regression",
        )))
        return run_quality("small", rubric, propose, checks, evaluate), events

    def test_each_failure_short_circuits_and_exhausts_tiers(self):
        stages = ["patch_scope", "build_lint", "done_when", "regression"]
        for index, stage in enumerate(stages):
            with self.subTest(stage=stage):
                result, events = self.run_case(fail=stage, rubric="rubric")
                self.assertEqual(result.status, "new_task")
                self.assertEqual(len(result.failures), 6)
                self.assertEqual([event for event in events if isinstance(event, str)],
                                 stages[:index + 1] * 6)
                self.assertEqual([event[1] for event in events if event[0] == "propose"],
                                 ["small", "small", "medium", "medium", "large", "large"])
                self.assertEqual([event[3] for event in events if event[0] == "propose"],
                                 [None] + [f"{stage}: bad output"] * 5)
                self.assertFalse(any(event[0] == "evaluate" for event in events))

    def test_budget_stop_and_grader_error_keep_the_candidate_without_task_retry(self):
        for budget, verdicts, status, evaluations in (
            (True, (), "stopped_budget", 0),
            (False, ("grader_error", "grader_error"), "held_for_review", 2),
            (False, ("grader_error", "satisfied"), "passed", 2),
        ):
            with self.subTest(status=status):
                result, events = self.run_case(rubric="rubric", budget=budget, verdicts=verdicts)
                self.assertEqual(result.status, status)
                self.assertEqual(result.candidate.patch, "patch")
                self.assertEqual(result.failures, ())
                self.assertEqual(sum(event[0] == "propose" for event in events), 1)
                self.assertEqual(len(result.evaluations), evaluations)
                self.assertEqual(
                    [event[-1] for event in events if event[0] == "evaluate"],
                    [1] if budget else [1, 2],
                )

    def test_unsatisfied_verdicts_retry_the_task(self):
        result, events = self.run_case(
            rubric="rubric", verdicts=("needs_revision", "failed", "satisfied"),
        )
        self.assertEqual(result.status, "passed")
        self.assertEqual(result.tier, "medium")
        self.assertEqual(result.failures, ("needs_revision", "failed"))
        self.assertEqual([event[3] for event in events if event[0] == "propose"],
                         [None, "needs_revision", "failed"])
