import unittest
from uuid import UUID

from orchestrator.coordinator import ReceiptIndex


class ReceiptTests(unittest.TestCase):
    def test_distinct_paid_calls_keep_distinct_ids_and_replay_is_deduplicated(self):
        index = ReceiptIndex(UUID(int=1))
        execution = index.add("native-execution", ("execution", 1))
        evaluator = index.add("native-evaluator", ("evaluator", 1))
        self.assertNotEqual(execution, evaluator)
        self.assertIsNone(index.add("native-execution", ("execution", 1)))
        with self.assertRaises(ValueError):
            index.add("native-execution", ("evaluator", 1))
