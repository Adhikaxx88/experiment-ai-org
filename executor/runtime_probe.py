"""Exercise T19 hook behavior using the real Executor and disposable Git repos."""

from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from contracts import Subtask
from control.t16 import RunControl, RunStopped, Watchdog, WatchdogExpired
from gateway.transport import CompletionReceipt

from executor.integration import FixtureChecks, FixtureInterrupted, RuntimeHooks, RuntimeStop, execute_fixture
from executor.integration_probe import configured_repo
from executor.quality import ProposalError
from executor.test_worktrees import git


class RuntimeProbe(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(
            TemporaryDirectory(prefix="runtime-fixture-", dir=Path(__file__).resolve().parent)
        )
        self.root = Path(scratch)
        self.repo, self.base = configured_repo(self.root)
        self.checkout = self.root / "task"
        self.task = Subtask(uuid4(), uuid4(), "Add", "Check", "small", context=("calculator.py",))
        self.dispatched = []
        self.checks_run = []
        self.reason = None

    def transport(self, alias, messages, _max_tokens):
        payload = json.loads(messages[0]["content"])
        self.dispatched.append(payload)
        result = (
            {"verdict": "satisfied"} if payload["role"] == "evaluator"
            else {"summary": "Add", "files": {"calculator.py": "def add(a, b):\n    return a + b\n"}}
        )
        return json.dumps(result), CompletionReceipt(f"native-{len(self.dispatched)}", 1, 1, 2, alias)

    def execute(self, hooks, *, transport=None, rubric=False):
        def build(path):
            self.assertTrue((path / "calculator.py").is_file())
            self.checks_run.append("build")
            return None

        return execute_fixture(
            replace(self.task, rubric="Check the addition" if rubric else None),
            self.repo, self.checkout, self.base,
            transport=transport or self.transport, allowed_files=("calculator.py",),
            checks=FixtureChecks(build, lambda _: None, lambda _: None), hooks=hooks,
        )

    def checkpoint(self):
        if self.reason:
            raise RuntimeStop(self.reason)

    def test_tool_limit_refuses_actual_check_before_callback(self):
        admitted = []
        control = RunControl(model_limit=40, tool_limit=4)

        def tool(name, action):
            def execute():
                admitted.append(name)
                return action()
            try:
                return control.dispatch("tool", execute)
            except RunStopped as stop:
                raise RuntimeStop(stop.reason) from stop

        with self.assertRaises(FixtureInterrupted) as caught:
            self.execute(RuntimeHooks(tool=tool))
        stop = caught.exception
        self.assertEqual(stop.reason, "limit")
        self.assertEqual(admitted, ["prepare_checkout", "prepare_checks", "write_commit", "patch_scope"])
        self.assertEqual(control.calls["tool"], 4)
        self.assertEqual(self.checks_run, [])
        self.assertEqual(len(self.dispatched), 1)
        self.assertEqual(stop.artifact.commit, git(self.checkout, "rev-parse", "HEAD"))
        self.assertEqual([call.receipt.native_request_id for call in stop.calls], ["native-1"])
        self.assertFalse(list(self.root.glob("t14-check-*")))

    def test_stop_after_commit_keeps_artifact_and_does_not_validate(self):
        progress = []
        started = []

        def observe(event):
            progress.append(event)
            if event.startswith("commit:"):
                self.reason = "user"

        with self.assertRaises(FixtureInterrupted) as caught:
            self.execute(RuntimeHooks(
                checkpoint=self.checkpoint, progress=observe,
                attempt_started=lambda *args: started.append(args),
            ))
        stop = caught.exception
        self.assertEqual(stop.reason, "user")
        self.assertEqual(started, [("small", 1)])
        self.assertEqual(progress, ["receipt:native-1", f"commit:{stop.artifact.commit}"])
        self.assertEqual(self.checks_run, [])
        self.assertEqual(len(stop.calls), 1)
        self.assertFalse(list(self.root.glob("t14-check-*")))

    def test_receipt_survives_stop_during_admitted_evaluation(self):
        def transport(*args):
            response = self.transport(*args)
            if self.dispatched[-1]["role"] == "evaluator":
                self.reason = "user"
            return response

        with self.assertRaises(FixtureInterrupted) as caught:
            self.execute(RuntimeHooks(checkpoint=self.checkpoint), transport=transport, rubric=True)
        stop = caught.exception
        self.assertEqual(stop.reason, "user")
        self.assertEqual(stop.artifact.commit, git(self.checkout, "rev-parse", "HEAD"))
        self.assertEqual([call.status for call in stop.calls], ["completed", "completed"])
        self.assertEqual([call.receipt.native_request_id for call in stop.calls], ["native-1", "native-2"])
        self.assertEqual([call.role for call in stop.calls], ["execution", "evaluator"])
        self.assertEqual(len(self.dispatched), 2)

    def test_stop_during_first_completion_keeps_receipt_without_writing(self):
        def transport(*args):
            response = self.transport(*args)
            self.reason = "budget"
            return response

        with self.assertRaises(FixtureInterrupted) as caught:
            self.execute(RuntimeHooks(checkpoint=self.checkpoint), transport=transport)
        stop = caught.exception
        self.assertEqual(stop.reason, "budget")
        self.assertIsNone(stop.artifact)
        self.assertEqual([call.receipt.native_request_id for call in stop.calls], ["native-1"])
        self.assertFalse((self.checkout / "calculator.py").exists())
        self.assertEqual(git(self.checkout, "rev-parse", "HEAD"), self.base)

    def test_model_admission_stop_does_not_create_a_call_record(self):
        def refuse(*args):
            raise RuntimeStop("limit")

        with self.assertRaises(FixtureInterrupted) as caught:
            self.execute(RuntimeHooks(), transport=refuse)
        self.assertEqual(caught.exception.reason, "limit")
        self.assertEqual(caught.exception.calls, ())
        self.assertIsNone(caught.exception.artifact)
        self.assertFalse(self.dispatched)

    def test_attempt_boundary_maps_watchdog_during_validation_to_retry(self):
        started, progress = [], []
        now = 0.0
        watchdog = Watchdog(lambda: now)

        @contextmanager
        def boundary(tier, attempt):
            try:
                yield
            except WatchdogExpired as error:
                raise ProposalError(str(error)) from error

        def tool(name, action):
            nonlocal now
            if name == "build_lint" and started == [("small", 1)]:
                now = 180.0
                watchdog.poll()
            return action()

        result = self.execute(RuntimeHooks(
            tool=tool, progress=progress.append, attempt_boundary=boundary,
            attempt_started=lambda *args: started.append(args),
        ))
        self.assertEqual(result.quality.status, "passed")
        self.assertEqual(result.quality.failures, ("execution: no_progress",))
        self.assertEqual(started, [("small", 1), ("small", 2)])
        self.assertEqual(self.dispatched[-1]["feedback"], "execution: no_progress")
        self.assertEqual([call.receipt.native_request_id for call in result.calls], ["native-1", "native-2"])
        self.assertIn(f"commit:{result.artifact.commit}", progress)
        self.assertEqual([event for event in progress if event.startswith("check:")],
                         ["check:patch_scope", "check:patch_scope", "check:build_lint",
                          "check:done_when", "check:regression"])

    def test_unmapped_validation_error_does_not_retry(self):
        def tool(name, action):
            if name == "build_lint":
                raise LookupError("unexpected runtime error")
            return action()

        with self.assertRaisesRegex(LookupError, "unexpected runtime error"):
            self.execute(RuntimeHooks(tool=tool))
        self.assertEqual(len(self.dispatched), 1)
        self.assertFalse(list(self.root.glob("t14-check-*")))


if __name__ == "__main__":
    unittest.main()
