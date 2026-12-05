"""Exercise parallel runtime dispatch with deterministic network-free calls."""

from dataclasses import asdict, replace
from decimal import Decimal
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID

from contracts import Subtask
from executor.integration import CallRecord
from gateway.budget import BudgetExceeded
from gateway.transport import CompletionReceipt

from orchestrator.fixture import calculator_request
from orchestrator.runtime import IntegrationResult, start_fixture
from orchestrator.runtime_settings import CallLimits, RuntimeSettings


RUN = UUID(int=28)
A, B, C, D = (UUID(int=n) for n in range(1, 5))


def job(task_id, file, *, after=()):
    task = Subtask(task_id, RUN, str(task_id), "check", "small", after, (file,))
    return task, (file,), None


class RuntimeDispatchTests(unittest.TestCase):
    def launch(self, specs, *, settings=RuntimeSettings(), provider=None, outcome=None):
        receipts = []
        integrated = []

        def transport(alias, messages, maximum):
            payload = json.loads(messages[0]["content"])
            if payload["role"] == "planning":
                drafts = []
                for item, tier in zip(calculator_request(nested=True).outcomes,
                                      ("small", "small", "medium"), strict=True):
                    draft = asdict(item)
                    draft["outcome"] = draft.pop("key")
                    draft["tier"] = tier
                    drafts.append(draft)
                drafts[-1]["rubric"] = payload["rubric"]
                content = json.dumps(drafts)
                native_id = "planning"
            else:
                if provider:
                    provider(UUID(payload["task_id"]))
                native_id = payload["task_id"]
                content = "{}"
            return content, CompletionReceipt(native_id, 1, 1, 2, alias)

        def fake_executor(handle, task, *args, **kwargs):
            payload = {"role": "execution", "task_id": str(task.id), "attempt_id": str(task.id)}
            _, receipt = kwargs["transport"](task.tier, [{"role": "user",
                                               "content": json.dumps(payload)}], 100)
            call = CallRecord(task.id, task.id, 1, "execution", task.tier, None, receipt, "completed")
            artifact = SimpleNamespace(branch=f"subagent/{task.id}", commit=str(task.id))
            status, tier, failures = outcome(task) if outcome else ("passed", task.tier, ())
            quality = SimpleNamespace(status=status, tier=tier, checks=(), failures=failures,
                                      evaluations=())
            return SimpleNamespace(artifact=artifact, quality=quality, calls=(call, call))

        for target, kwargs in (
            ("calculator_specs", {"return_value": specs}),
            ("_executor_with_hooks", {"side_effect": fake_executor}),
        ):
            patcher = patch(f"orchestrator.runtime.{target}", **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

        def record(call):
            receipts.append(call.receipt.native_request_id)
            return Decimal("0.01")

        def integrate(batch):
            integrated.append(batch)
            return IntegrationResult(True, "tested")

        handle = start_fixture(RUN, Path("repo"), Path("checkout"), "base",
                               goal="calculator", transport=transport, record_paid=record,
                               integrate=integrate, settings=settings)
        return handle, receipts, integrated

    def test_two_calls_overlap_and_same_file_and_dependency_wait(self):
        a_entered, c_entered, release = Event(), Event(), Event()

        def provider(task_id):
            if task_id in (A, C):
                (a_entered if task_id == A else c_entered).set()
                if not release.wait(8):
                    raise TimeoutError("expected overlapping calls")

        handle, receipts, batches = self.launch((
            job(A, "same.py"), job(B, "same.py"), job(C, "other.py"),
            job(D, "dependent.py", after=(A,)),
        ), provider=provider)
        try:
            self.assertTrue(a_entered.wait(5) and c_entered.wait(5))
            view = handle.snapshot()
            self.assertEqual({task.id for task in view.tasks if task.status == "running"}, {A, C})
            events = {(event.task_id, event.event) for event in view.scheduler_trace}
            self.assertIn((B, "waiting_files"), events)
            self.assertIn((D, "waiting_dependencies"), events)
        finally:
            release.set()
        view = handle.wait(10)
        self.assertEqual(view.status, "passed", view.error)
        self.assertCountEqual(receipts, ["planning", *map(str, (A, B, C, D))])
        self.assertEqual(len(batches), 1)
        print("overlap: A and C admitted simultaneously; B waited on A's file and D on A's pass")

    def test_cap_one_serializes_ready_jobs(self):
        entered, release = Event(), Event()

        def provider(task_id):
            if task_id == A:
                entered.set()
                if not release.wait(8):
                    raise TimeoutError("release A")

        handle, _, _ = self.launch((job(A, "a.py"), job(B, "b.py")),
                                   settings=RuntimeSettings(concurrency=1), provider=provider)
        try:
            self.assertTrue(entered.wait(5))
            view = handle.snapshot()
            self.assertEqual(view.model_calls, 2)
            self.assertTrue(any((event.task_id, event.event) == (B, "waiting_capacity")
                                for event in view.scheduler_trace))
        finally:
            release.set()
        self.assertEqual(handle.wait(10).status, "passed")
        print("cap one: B waited for capacity while A's call was held")

    def test_exhausted_intake_carries_all_gaps_once_and_keeps_dependents_blocked(self):
        gaps = ("missing division check", "regression output line one\nline two")
        handle, receipts, batches = self.launch(
            (job(A, "a.py"), job(B, "b.py", after=(A,)), job(C, "c.py")),
            outcome=lambda task: ("passed", task.tier, ()) if task.id == C else ("new_task", "large", gaps),
        )
        view = handle.wait(10)
        intake, = [event for event in view.scheduler_trace if event.event == "intake_exhausted_large"]
        self.assertEqual((intake.source_id, intake.failure_gaps), (A, gaps))
        tasks = {task.id: task for task in view.tasks}
        self.assertEqual(tasks[intake.task_id].context[-2:], gaps)
        self.assertEqual(tasks[B].status, "queued")
        self.assertEqual(tasks[C].status, "succeeded")
        self.assertEqual(tasks[intake.task_id].status, "failed")
        self.assertEqual({task_id for task_id, _ in view.retained}, {A, C, intake.task_id})
        self.assertCountEqual(receipts, ["planning", str(A), str(C), str(intake.task_id)])
        self.assertEqual(view.status, "failed")
        self.assertEqual(batches, [])
        print(f"intake: {A} -> {intake.task_id}, gaps={intake.failure_gaps!r}, dependent B stayed queued")

    def test_settings_validation_and_override_cap_precedes_provider(self):
        self.assertEqual(RuntimeSettings(), RuntimeSettings(concurrency=2, limits=CallLimits(40, 100)))
        for invalid in (0, -1, True, 1.25):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                RuntimeSettings(concurrency=invalid)
        for invalid in (-1, True, 1.25):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                CallLimits(model=invalid)
        handle, receipts, batches = self.launch(
            (job(A, "a.py"), job(B, "b.py")), settings=RuntimeSettings(limits=CallLimits(model=1)),
            provider=lambda _: self.fail("over-cap provider dispatch"),
        )
        view = handle.wait(10)
        self.assertEqual((view.status, view.stop_reason, view.model_calls), ("stopped", "limit", 1))
        self.assertEqual(receipts, ["planning"])
        self.assertEqual(batches, [])

    def test_parallel_budget_stop_drains_admitted_receipt_and_closes_dispatch(self):
        entered, release = Event(), Event()

        def provider(task_id):
            if task_id == A:
                entered.set()
                if not release.wait(8):
                    raise TimeoutError("release admitted call")
            elif task_id == C:
                if not entered.wait(5):
                    raise TimeoutError("A was never admitted")
                raise BudgetExceeded("refused")
            else:
                self.fail("dispatched after budget refusal")

        handle, receipts, batches = self.launch(
            (job(A, "a.py"), job(C, "c.py"), job(B, "b.py", after=(A,))), provider=provider,
        )
        try:
            self.assertTrue(entered.wait(5))
            from time import monotonic, sleep
            deadline = monotonic() + 5
            while handle.snapshot().stop_reason is None and monotonic() < deadline:
                sleep(0.01)
            self.assertEqual(handle.snapshot().stop_reason, "budget")
        finally:
            release.set()
        view = handle.wait(10)
        self.assertEqual((view.status, view.stop_reason), ("stopped", "budget"))
        self.assertEqual({task.id: task.status for task in view.tasks},
                         {A: "cancelled", C: "cancelled", B: "queued"})
        self.assertCountEqual(receipts, ["planning", str(A)])
        self.assertEqual([task_id for task_id, _ in view.retained], [A])
        self.assertFalse(view.passing)
        self.assertTrue(any(event.task_id == C and event.event == "stopped_budget"
                            for event in view.scheduler_trace))
        print("parallel budget: refused C, drained A's receipt and retained artifact, B never dispatched")
        self.assertEqual(batches, [])
