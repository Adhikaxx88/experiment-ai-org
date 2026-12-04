from dataclasses import asdict
from decimal import Decimal
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from uuid import UUID

from control.t16 import WatchdogExpired
from gateway.budget import BudgetExceeded

from gateway.transport import CompletionReceipt

from orchestrator.fixture import calculator_request
from orchestrator.runtime import CallLimits, IntegrationResult, RuntimeStopped, RunBoundary, start_fixture


class RunBoundaryTests(unittest.TestCase):
    def test_default_caps_and_both_admission_gates(self):
        self.assertEqual((CallLimits().model, CallLimits().tool), (40, 100))
        for kind in ("model", "tool"):
            with self.subTest(kind=kind):
                boundary = RunBoundary(CallLimits(model=1, tool=1), clock=lambda: 0)
                self.assertEqual(boundary.admit(kind, lambda: "executed"), "executed")
                with self.assertRaisesRegex(RuntimeStopped, "limit"):
                    boundary.admit(kind, lambda: self.fail("limited action ran"))
                with self.assertRaisesRegex(RuntimeStopped, "limit"):
                    boundary.admit("tool", lambda: self.fail("action after stop"))
                self.assertEqual(boundary.control.calls[kind], 1)

    def test_budget_stays_distinct_and_user_stop_is_cooperative(self):
        def refuse():
            raise BudgetExceeded("fixture")

        budget = RunBoundary(CallLimits(), clock=lambda: 0)
        with self.assertRaisesRegex(RuntimeStopped, "budget"):
            budget.admit("model", refuse)
        budget.stop()
        self.assertEqual(budget.stop_reason, "budget")
        user = RunBoundary(CallLimits(), clock=lambda: 0)
        admitted = Event()
        def stop_during_call():
            user.stop()
            admitted.set()
            return "settled"
        self.assertEqual(user.admit("model", stop_during_call), "settled")
        self.assertTrue(admitted.is_set())
        with self.assertRaisesRegex(RuntimeStopped, "user"):
            user.admit("model", lambda: self.fail("action after stop"))

    def test_watchdog_resets_on_observed_output_and_expires_when_silent(self):
        now = [0]
        boundary = RunBoundary(CallLimits(), clock=lambda: now[0])
        boundary.attempt(UUID(int=1), 1, "small")
        now[0] = 170
        boundary.progress("native-output")
        now[0] = 180
        boundary.poll()
        now[0] = 350
        with self.assertRaises(WatchdogExpired):
            boundary.poll()
        self.assertIsNone(boundary.stop_reason)
        boundary.attempt(UUID(int=1), 2, "small")
        boundary.poll()

    def test_configured_default_limits_refuse_the_41st_model_and_101st_tool(self):
        for kind, limit in (("model", 40), ("tool", 100)):
            with self.subTest(kind=kind):
                boundary = RunBoundary(CallLimits(), clock=lambda: 0)
                for _ in range(limit):
                    boundary.admit(kind, lambda: None)
                with self.assertRaisesRegex(RuntimeStopped, "limit"):
                    boundary.admit(kind, lambda: self.fail("admission exceeded default"))
                self.assertEqual(boundary.control.calls[kind], limit)

    def start_stub(self, combined, record_paid=lambda _: Decimal("0.0005")):
        receipt = CompletionReceipt("plan-fixture", 1, 1, 2, "fixture-large")

        def transport(alias, messages, maximum):
            payload = json.loads(messages[0]["content"])
            self.assertEqual((alias, maximum), ("large", 20))
            drafts = []
            for outcome, tier in zip(calculator_request(nested=True).outcomes,
                                     ("small", "small", "medium"), strict=True):
                draft = asdict(outcome)
                draft["outcome"] = draft.pop("key")
                draft["tier"] = tier
                if outcome.key == "C":
                    draft["rubric"] = payload["rubric"]
                drafts.append(draft)
            return json.dumps(drafts), receipt

        def execute(handle, task, settle_calls, *args, **kwargs):
            self.assertEqual(task.run_id, handle.snapshot().run_id)
            artifact = SimpleNamespace(branch=f"subagent/{task.id}", commit=str(task.id))
            quality = SimpleNamespace(status="passed", tier=task.tier, checks=(), failures=(), evaluations=())
            return SimpleNamespace(artifact=artifact, quality=quality, calls=())

        patcher = patch("orchestrator.runtime._executor_with_hooks", side_effect=execute)
        patcher.start()
        self.addCleanup(patcher.stop)
        return start_fixture(UUID(int=19), Path("repo"), Path("root"), "base",
                             goal="Build my calculator.", transport=transport,
                             record_paid=record_paid, integrate=combined)

    def test_combined_test_failure_keeps_passing_artifacts_and_does_not_report_pass(self):
        def combined(batch):
            self.assertEqual(len(batch.artifacts), 3)
            self.assertEqual(batch.run_base, "base")
            return IntegrationResult(False, detail="Combined check failed")

        handle = self.start_stub(combined)
        view = handle.wait(15)
        self.assertEqual((view.status, view.error, view.stop_reason),
                         ("failed", "Combined check failed", None))
        self.assertEqual(len(view.passing), 3)
        self.assertEqual(view.cost_usd, Decimal("0.0005"))
        self.assertEqual(view.integration, IntegrationResult(False, detail="Combined check failed"))
        handle.stop()
        self.assertIsNone(handle.snapshot().stop_reason)

    def test_wait_drains_an_admitted_integration_without_publishing_its_late_pass(self):
        entered, released = Event(), Event()

        def combined(batch):
            entered.set()
            self.assertTrue(released.wait(10))
            return IntegrationResult(True, tested_commit="late")

        handle = self.start_stub(combined)
        try:
            self.assertTrue(entered.wait(5))
            handle.stop()
            self.assertEqual(handle.snapshot().stop_reason, "user")
            with self.assertRaises(TimeoutError):
                handle.wait(0)
        finally:
            released.set()
        view = handle.wait(10)
        self.assertEqual((view.status, view.stop_reason), ("stopped", "user"))
        self.assertIsNone(view.integration)
        self.assertEqual(len(view.passing), 3)

    def test_receipt_survives_an_accounting_callback_failure(self):
        def accounting_unavailable(_call):
            raise OSError("Fixture ledger unavailable")

        view = self.start_stub(lambda _: self.fail("Integration ran"),
                               record_paid=accounting_unavailable).wait(10)
        self.assertEqual(view.status, "failed")
        self.assertIn("Fixture ledger unavailable", view.error)
        self.assertEqual(view.cost_usd, Decimal("0"))
        self.assertEqual(len(view.unsettled), 1)
        self.assertEqual(view.unsettled[0].receipt.native_request_id, "plan-fixture")
