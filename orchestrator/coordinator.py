"""Local T14 coordinator for the pinned Executor and Gateway fixture APIs."""

from dataclasses import asdict
import json
from uuid import uuid5

from executor.integration import execute_fixture
from executor.runner import PassingParent
from gateway.budget import BudgetExceeded

from orchestrator.fixture import Brief, PlanningResponse, plan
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


class Coordinator:
    def __init__(self, run_id, specs, repository, root, base, transport):
        self.run_id = run_id
        self.repository, self.root, self.base = repository, root, base
        self.transport = transport
        self.specs = {task.id: (files, checks) for task, files, checks in specs}
        self.scheduler = Scheduler(run_id, tuple(Job(task, files) for task, files, _ in specs))
        self.passing = {}

    def execute(self, task_id):
        if task_id not in self.scheduler.active:
            raise ValueError("Only a dispatched task can execute")
        task = next(task for task in self.scheduler.subtasks if task.id == task_id)
        parents = tuple(PassingParent(parent_id, self.passing[parent_id].branch)
                        for parent_id in task.depends_on)
        files, checks = self.specs[task_id]
        return execute_fixture(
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
            self.scheduler.step(ExhaustedLarge(task_id, followup_goal, final_tier=quality.tier))
            for entry in self.scheduler.trace:
                if entry.event == "intake_exhausted_large" and entry.source_id == task_id:
                    self.specs[entry.task_id] = self.specs[task_id]
        else:
            raise AssertionError(f"Unexpected fixture result: {quality.status}")
        print(json.dumps({
            "task_id": task_id, "status": quality.status, "final_tier": quality.tier,
            "checks": quality.checks, "failures": quality.failures,
            "evaluations": [asdict(evaluation) for evaluation in quality.evaluations],
            "calls": [asdict(call) for call in result.calls],
            "artifact_commit": result.artifact.commit if result.artifact else None,
        }, default=str))
