import unittest
from uuid import uuid4

from worker.evaluators.governed import ActionOutcome, quality_loop


class QualityLoopTests(unittest.TestCase):
    def test_bounded_revisions_and_verified_release(self):
        digest = "a" * 64
        attempts = []
        def produce(tier, attempt):
            attempts.append((tier, attempt))
            return ActionOutcome("COMPLETED", uuid4(), digest)
        def verify(candidate):
            return ActionOutcome("COMPLETED", uuid4(), digest,
                                 "REJECTED" if len(attempts) < 3 else "VERIFIED")
        released = ActionOutcome("COMPLETED", uuid4(), digest)
        result = quality_loop("small", produce, verify, lambda *_: released)
        self.assertEqual(result.attempts, (("small", 1), ("small", 2), ("medium", 1)))
        self.assertEqual(result.receipt, released.receipt)

    def test_denials_unknown_and_grader_failures(self):
        def unreachable(*args):
            self.fail("later action unexpectedly dispatched")
        for state in ("DENY", "QUOTA_EXHAUSTED", "NEEDS_REVIEW", "WAITING_APPROVAL"):
            result = quality_loop("large", lambda *_: ActionOutcome(state), unreachable, unreachable)
            self.assertEqual(result.state, state)
            self.assertEqual(len(result.attempts), 1)
        candidate = ActionOutcome("COMPLETED", uuid4(), "abc")
        result = quality_loop("small", lambda *_: candidate, lambda *_: ActionOutcome(
            "COMPLETED", uuid4(), "abc", "EVALUATOR_ERROR"), unreachable)
        self.assertEqual(result.state, "EVALUATOR_ERROR")
        self.assertEqual(len(result.attempts), 1)
