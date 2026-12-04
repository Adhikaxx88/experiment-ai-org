from dataclasses import asdict
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from contracts import Subtask
from orchestrator.coordinator import Coordinator, ReceiptIndex, calculator_specs, plan_calculator
from orchestrator.fixture import CALCULATOR, calculator_request


class ReceiptTests(unittest.TestCase):
    def test_distinct_paid_calls_keep_distinct_ids_and_replay_is_deduplicated(self):
        index = ReceiptIndex(UUID(int=1))
        execution = index.add("native-execution", ("execution", 1))
        evaluator = index.add("native-evaluator", ("evaluator", 1))
        self.assertNotEqual(execution, evaluator)
        self.assertIsNone(index.add("native-execution", ("execution", 1)))
        with self.assertRaises(ValueError):
            index.add("native-execution", ("evaluator", 1))

class NestedCalculatorTests(unittest.TestCase):
    def test_nested_plan_and_dispatch_preserve_exact_write_scope_and_parent_gates(self):
        run_id = UUID(int=17)
        nested = calculator_request(nested=True)
        self.assertIs(calculator_request(), CALCULATOR)
        self.assertIn("src/calculator.py", nested.goal)
        drafts = []
        for outcome, tier in zip(nested.outcomes, ("small", "small", "medium"), strict=True):
            draft = asdict(outcome)
            draft["outcome"] = draft.pop("key")
            draft["tier"] = tier
            drafts.append(draft)

        receipt = SimpleNamespace(native_request_id="fixture-planner")
        transport = Mock(return_value=(json.dumps(drafts), receipt))
        record = Mock(return_value=Decimal("0.0005"))
        a, b, c = plan_calculator(run_id, nested, transport, record).subtasks
        record.assert_called_once_with(receipt)
        tier, messages, maximum = transport.call_args.args
        self.assertEqual((tier, maximum), ("large", 20))
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(json.loads(messages[0]["content"])["goal"], nested.goal)
        self.assertEqual([task.run_id for task in (a, b, c)], [run_id] * 3)
        self.assertEqual([task.tier for task in (a, b, c)], ["small", "small", "medium"])
        self.assertEqual([task.depends_on for task in (a, b, c)], [(), (a.id,), (b.id,)])
        self.assertEqual([task.context for task in (a, b, c)], [
            ("src/calculator.py",), ("src/calculator.py",),
            ("src/calculator.py", "test_calculator.py"),
        ])
        self.assertIn("from src.calculator import", a.done_when)
        self.assertIn("src.calculator.divide(1, 0)", b.done_when)
        self.assertIn("src.calculator", c.done_when)

        specs = calculator_specs((a, b, c), nested=True)
        coordinator = Coordinator(run_id, specs, Path("repo"), Path("checkouts"), "base", transport)
        coordinator.scheduler.step()
        previous = ()
        with patch("orchestrator.coordinator.execute_fixture") as execute:
            for task, files in zip((a, b, c), (
                ("src/calculator.py",), ("src/calculator.py",), ("test_calculator.py",),
            ), strict=True):
                self.assertEqual(coordinator.scheduler.active, (task.id,))
                self.assertEqual(coordinator.scheduler._state["jobs"][task.id].files, files)
                artifact = SimpleNamespace(branch=f"subagent/{task.id}", commit=f"commit-{task.id}")
                execute.return_value = SimpleNamespace(
                    quality=SimpleNamespace(status="passed", tier=task.tier, failures=(),
                                            evaluations=(), checks=("done_when",)),
                    artifact=artifact, calls=(),
                )
                coordinator.report(task.id, coordinator.execute(task.id))
                args, kwargs = execute.call_args
                self.assertEqual(args[0].id, task.id)
                self.assertEqual(kwargs["allowed_files"], files)
                self.assertEqual(tuple((parent.subtask_id, parent.branch)
                                       for parent in kwargs["parents"]), previous)
                previous = ((task.id, artifact.branch),)
            self.assertEqual(execute.call_count, 3)
        self.assertEqual(coordinator.scheduler.active, ())

    def test_nested_checks_require_the_actual_src_module(self):
        a, b, c = (
            Subtask(UUID(int=n), UUID(int=17), "fixture", "check", "small", context=outcome.context)
            for n, outcome in enumerate(calculator_request(nested=True).outcomes, start=1)
        )
        (_, _, check_a), (_, _, check_b), (_, _, check_c) = calculator_specs((a, b, c), nested=True)
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "src").mkdir()
            source = (
                "def add(a,b): return a+b\n"
                "def subtract(a,b): return a-b\n"
                "def multiply(a,b): return a*b\n"
                "def divide(a,b): return a/b\n"
            )
            (path / "src/calculator.py").write_text(source)
            (path / "calculator.py").write_text(source)
            test = (
                "import unittest\nfrom MODULE import add, divide\n"
                "class Tests(unittest.TestCase):\n"
                "    def test_one(self): self.assertEqual(add(2,3),5)\n"
                "    def test_two(self):\n"
                "        with self.assertRaises(ZeroDivisionError): divide(1,0)\n"
            )
            suite = path / "test_calculator.py"
            suite.write_text(test.replace("MODULE", "calculator"))
            self.assertIsNotNone(check_c.done_when(path))
            suite.write_text(test.replace("MODULE", "src.calculator"))
            for check in (check_a, check_b, check_c):
                self.assertIsNone(check.done_when(path))
            self.assertIsNone(check_c.regression(path))
            (path / "src/calculator.py").write_text(source + "#\tbad style\n")
            self.assertIsNotNone(check_a.build_lint(path))
