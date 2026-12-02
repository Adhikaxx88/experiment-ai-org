import json
import subprocess
import sys
import unittest
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from uuid import uuid4


# The assigned base predates contracts/. Load the authorized blob without changing it.
root = Path(__file__).resolve().parents[1]
contracts = ModuleType("contracts")
sys.modules["contracts"] = contracts
source = subprocess.check_output(
    ["git", "show", "0d11e3b:contracts/__init__.py"], cwd=root
)
exec(compile(source, "0d11e3b:contracts/__init__.py", "exec"), contracts.__dict__)

from orchestrator.fixture import CALCULATOR, SINGLE, FakePlanner, plan


class PlannerTests(unittest.TestCase):
    def check_fixture(self, request):
        fake = FakePlanner()
        run_id = uuid4()
        result = plan(run_id, request, fake)
        self.assertEqual(fake.calls, [(request.goal, "large")])
        self.assertTrue(all(isinstance(task, contracts.Subtask) for task in result.subtasks))
        self.assertTrue(all(task.run_id == run_id for task in result.subtasks))
        self.assertEqual(result.trace["session_id"], str(run_id))
        self.assertEqual(result.trace["planning_call_id"], fake.call_id)
        self.assertEqual(result.trace["tier"], "large")
        self.assertEqual(result.cost_usd, {
            "planning": Decimal("0.000005"), "execution": Decimal("0"),
            "total": Decimal("0.000005"),
        })
        print(json.dumps(asdict(result), default=str))
        return result.subtasks

    def test_calculator(self):
        a, b, c = self.check_fixture(CALCULATOR)
        self.assertEqual(len({a.id, b.id, c.id}), 3)
        self.assertEqual([a.goal, b.goal, c.goal], [
            "Expose the four calculator operations", "Reject division by zero",
            "Add passing calculator tests",
        ])
        self.assertEqual([a.tier, b.tier, c.tier], ["small", "small", "medium"])
        self.assertEqual([a.depends_on, b.depends_on, c.depends_on], [(), (a.id,), (b.id,)])
        self.assertEqual([a.context, b.context, c.context], [
            ("calculator.py",), ("calculator.py",), ("calculator.py", "test_calculator.py"),
        ])
        self.assertEqual(a.done_when,
                         'python -c "from calculator import add, subtract, multiply, divide"')
        self.assertEqual(b.done_when,
                         "Call calculator.divide(1, 0) and verify it raises ZeroDivisionError.")
        self.assertEqual(c.done_when, "python -m unittest test_calculator")
        self.assertIsNone(a.rubric)
        self.assertIsNone(b.rubric)
        self.assertIsNone(c.rubric)

    def test_one_outcome(self):
        task, = self.check_fixture(SINGLE)
        self.assertEqual(task.goal, SINGLE.goal)
        self.assertEqual((task.tier, task.depends_on, task.context),
                         ("small", (), ("README.md",)))
        self.assertEqual(task.done_when, "Read README.md and apply the setup paragraph rubric.")
        self.assertEqual(task.rubric, "A first-time reader can identify the prerequisite and first command.")

    def test_self_check_rejects_invalid_briefs_without_replanning(self):
        changes = (
            {"outcome": "other"}, {"check": ""}, {"check": "looks good"},
            {"context": ("README.md",)}, {"tier": "large"}, {"after": ("C",)},
        )
        for change in changes:
            with self.subTest(change=change):
                fake = FakePlanner()
                response = fake(CALCULATOR.goal, "large")
                a, *rest = response.briefs
                bad = replace(response, briefs=(replace(a, **change), *rest))
                fake.calls.clear()
                def return_bad_brief(prompt, tier):
                    fake(prompt, tier)
                    return bad

                with self.assertRaises(ValueError):
                    plan(uuid4(), CALCULATOR, return_bad_brief)
                self.assertEqual(fake.calls, [(CALCULATOR.goal, "large")])

    def test_self_check_rejects_missing_rubric_and_extra_subtask(self):
        fake = FakePlanner()
        response = fake(SINGLE.goal, "large")
        task, = response.briefs
        for briefs in ((replace(task, rubric=None),), (task, task)):
            with self.subTest(briefs=briefs), self.assertRaises(ValueError):
                plan(uuid4(), SINGLE, lambda *_: replace(response, briefs=briefs))
