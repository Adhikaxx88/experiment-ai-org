"""Local T14 coordinator for the pinned Executor and Gateway fixture APIs."""

from dataclasses import asdict, replace
from functools import partial
import json
from uuid import uuid5

from executor.integration import execute_fixture
from executor.integration_probe import OPERATIONS, ZERO, checks
from executor.quality_probe import run_python
from executor.runner import PassingParent
from gateway.budget import BudgetExceeded

from orchestrator.fixture import Brief, NESTED_CALCULATOR_PATH, PlanningResponse, plan
from orchestrator.runtime_settings import DEFAULT_CONCURRENCY
from orchestrator.scheduler import BudgetStop, Completion, ExhaustedLarge, Job, Scheduler


class ReceiptIndex:
    def __init__(self, run_id):
        self.run_id = run_id
        self.records = {}

    def add(self, native_id, correlation):
        if native_id in self.records:
            if self.records[native_id] != correlation:
                raise ValueError(f"Conflicting receipt replay: {native_id}")
            return None
        self.records[native_id] = correlation
        return uuid5(self.run_id, native_id)


def plan_calculator(run_id, request, transport, record):
    def call(prompt, tier):
        content, receipt = transport(tier, [{"role": "user", "content": json.dumps({
            "role": "planning", "goal": prompt, "run_id": str(run_id),
            "rubric": request.outcomes[-1].rubric,
        })}], 20)
        cost = record(receipt)
        drafts = json.loads(content)
        briefs = tuple(Brief(**{
            **draft, "context": tuple(draft["context"]), "after": tuple(draft["after"]),
        }) for draft in drafts)
        # Actual planning cost is reconciled with the native receipt by the fixture.
        return PlanningResponse(briefs, receipt.native_request_id, cost)

    return plan(run_id, request, call)


def calculator_specs(tasks, *, nested: bool = False):
    """Build Coordinator specs for a validated three-task calculator plan."""
    a, b, c = tasks
    if not nested:
        return (
            (a, ("calculator.py",), checks(OPERATIONS)),
            (b, ("calculator.py",), checks(ZERO, OPERATIONS)),
            (c, ("test_calculator.py",), checks("", OPERATIONS + "\n" + ZERO, tests=True)),
        )

    path = NESTED_CALCULATOR_PATH
    test_file = "test_calculator.py"
    if (a.context, b.context, c.context) != ((path,), (path,), (path, test_file)):
        raise ValueError("Nested calculator specs require a validated nested plan")
    operations = OPERATIONS.replace("from calculator import", "from src.calculator import")
    zero = ZERO.replace("from calculator import", "from src.calculator import")

    def check_python(checkout, source):
        result = run_python(checkout, source)
        return (result.stderr or result.stdout or "Nested calculator check failed") if result.returncode else None

    def build_lint(checkout):
        return check_python(checkout, """
from pathlib import Path
paths = [Path("src/calculator.py")]
if Path("test_calculator.py").is_file():
    paths.append(Path("test_calculator.py"))
for path in paths:
    data = path.read_bytes()
    compile(data, str(path), "exec")
    assert bytes([9]) not in data, f"Tab found in {path}"
""")

    def test_nested_module(checkout):
        return check_python(checkout, """
from pathlib import Path
import sys
import unittest

suite = unittest.defaultTestLoader.loadTestsFromName("test_calculator")
result = unittest.TextTestRunner().run(suite)
assert result.wasSuccessful() and result.testsRun == 2, "Expected two passing calculator tests"
module = sys.modules.get("src.calculator")
assert module is not None and Path(module.__file__).resolve() == Path("src/calculator.py").resolve(), (
    "Calculator tests must load src/calculator.py as src.calculator"
)
""")

    return (
        (a, (path,), replace(checks(operations), build_lint=build_lint)),
        (b, (path,), replace(checks(zero, operations), build_lint=build_lint)),
        (c, (test_file,), replace(checks("", operations + "\n" + zero),
                                  build_lint=build_lint, done_when=test_nested_module)),
    )


class Coordinator:
    def __init__(self, run_id, specs, repository, root, base, transport, *, executor=None,
                 concurrency=DEFAULT_CONCURRENCY):
        self.run_id = run_id
        self.repository, self.root, self.base = repository, root, base
        self.transport = transport
        self.executor = executor
        self.specs = {task.id: (files, checks) for task, files, checks in specs}
        self.scheduler = Scheduler(run_id, tuple(Job(task, files) for task, files, _ in specs),
                                   concurrency=concurrency)
        self.passing = {}

    def execute(self, task_id):
        return self.prepare(task_id)()

    def prepare(self, task_id):
        """Capture passing parents and write scope before handing work to a thread."""
        if task_id not in self.scheduler.active:
            raise ValueError("Only a dispatched task can execute")
        task = next(task for task in self.scheduler.subtasks if task.id == task_id)
        parents = tuple(PassingParent(parent_id, self.passing[parent_id].branch)
                        for parent_id in task.depends_on)
        files, checks = self.specs[task_id]
        return partial(self.executor or execute_fixture,
            task, self.repository, self.root / str(task_id), self.base,
            transport=self.complete, allowed_files=files, checks=checks, parents=parents,
        )

    def complete(self, alias, messages, maximum):
        if self.scheduler.stop_reason == "budget":
            raise BudgetExceeded("Scheduler dispatch is closed for this run")
        return self.transport(alias, messages, maximum)

    def report(self, task_id, result, *, followup_goal=None):
        quality = result.quality
        if quality.status == "stopped_budget":
            self.scheduler.step(BudgetStop(self.run_id, task_id))
        elif quality.status == "passed":
            if result.artifact is None:
                raise AssertionError("Passing result requires an artifact")
            self.scheduler.step(Completion(task_id, passed=True))
            if self.scheduler.stop_reason is None:
                self.passing[task_id] = result.artifact
        elif quality.status == "new_task" and followup_goal:
            self.scheduler.step(ExhaustedLarge(
                task_id, followup_goal, final_tier=quality.tier, failure_gaps=tuple(quality.failures),
            ))
            for entry in self.scheduler.trace:
                if entry.event == "intake_exhausted_large" and entry.source_id == task_id:
                    self.specs[entry.task_id] = self.specs[task_id]
        elif quality.status in ("new_task", "held_for_review"):
            self.scheduler.step(Completion(task_id, passed=False))
        else:
            raise AssertionError(f"Unexpected fixture result: {quality.status}")
        print(json.dumps({
            "task_id": task_id, "status": quality.status, "final_tier": quality.tier,
            "checks": quality.checks, "failures": quality.failures,
            "evaluations": [asdict(evaluation) for evaluation in quality.evaluations],
            "calls": [asdict(call) for call in result.calls],
            "artifact_commit": result.artifact.commit if result.artifact else None,
        }, default=str))
