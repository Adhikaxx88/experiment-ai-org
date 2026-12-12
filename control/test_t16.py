from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest

from control.t16 import RunControl, RunStopped, Watchdog, WatchdogExpired
from merge.t15 import Fixture as CalculatorRepo, pinned


ROOT = Path(__file__).resolve().parent
QUALITY = pinned("quality")


class Clock:
    now = 0

    def __call__(self):
        return self.now


def quality_run(propose):
    checks = QUALITY.QualityChecks(*[lambda candidate: None] * 4)
    return QUALITY.run_quality("small", None, propose, checks, None)


class RunControlTests(unittest.TestCase):
    def test_model_and_tool_caps_close_dispatch_without_retry(self):
        for kind, other in (("model", "tool"), ("tool", "model")):
            with self.subTest(kind=kind):
                control = RunControl(model_limit=2, tool_limit=2)
                attempts, saved = [], []

                def propose(tier, attempt, feedback):
                    attempts.append(tier)
                    control.dispatch(other, lambda: saved.append(other))
                    for _ in range(3):
                        control.dispatch(kind, lambda: saved.append(kind))
                    self.fail("Dispatch must stop at the cap")

                with self.assertRaises(RunStopped) as stopped:
                    quality_run(propose)
                self.assertEqual(stopped.exception.reason, "limit")
                self.assertEqual(control.stop_reason, "limit")
                self.assertEqual(control.calls, {kind: 2, other: 1})
                self.assertEqual(attempts, ["small"])
                for channel in ("model", "tool"):
                    with self.assertRaises(RunStopped):
                        control.dispatch(channel, lambda: self.fail("Dispatch reopened"))
                control.stop()
                self.assertEqual(control.stop_reason, "limit")
                self.assertEqual(saved, [other, kind, kind])

    def test_elapsed_threshold_with_fewer_than_ten_bad_checks(self):
        clock = Clock()
        watchdog = Watchdog(clock)
        for clock.now in (15, 165, 179):
            watchdog.poll()
        self.assertEqual(watchdog.bad_checks, 2)
        clock.now = 180
        with self.assertRaises(WatchdogExpired) as expired:
            watchdog.poll()
        self.assertEqual(expired.exception.reason, "no_progress")
        self.assertLess(watchdog.bad_checks, 10)

    def test_ten_bad_checks_before_three_minutes(self):
        clock = Clock()
        watchdog = Watchdog(clock)
        for clock.now in range(15, 150, 15):
            watchdog.poll()
            watchdog.poll()  # Extra polls do not consume a health-check interval.
        self.assertEqual(watchdog.bad_checks, 9)
        clock.now = 150
        with self.assertRaises(WatchdogExpired) as expired:
            watchdog.poll()
        self.assertEqual(expired.exception.reason, "bad_checks")
        self.assertEqual(watchdog.bad_checks, 10)

    def test_observable_progress_resets_both_watchdog_thresholds(self):
        for event in ("output:line-1", "milestone:tests-started"):
            with self.subTest(event=event):
                clock = Clock()
                watchdog = Watchdog(clock)
                control = RunControl(model_limit=2, tool_limit=2)

                def active_tool():
                    for clock.now in range(15, 150, 15):
                        watchdog.poll()
                    self.assertEqual(watchdog.bad_checks, 9)
                    clock.now = 145
                    watchdog.progress(event)
                    self.assertEqual(watchdog.bad_checks, 0)
                    clock.now = 150
                    watchdog.poll()
                    self.assertEqual(watchdog.bad_checks, 0)
                    clock.now = 180
                    watchdog.progress(event)  # Replaying the same event is silent.
                    watchdog.poll()
                    self.assertEqual(watchdog.bad_checks, 1)
                    clock.now = 325
                    with self.assertRaises(WatchdogExpired) as expired:
                        watchdog.poll()
                    self.assertEqual(expired.exception.reason, "no_progress")

                control.dispatch("tool", active_tool)

    def test_watchdog_failure_retries_then_escalates_in_quality_loop(self):
        for reason in ("no_progress", "bad_checks"):
            with self.subTest(reason=reason):
                clock = Clock()
                attempts = []
                control = RunControl(model_limit=3, tool_limit=2)

                def propose(tier, attempt, feedback):
                    attempts.append((tier, attempt, feedback))
                    watchdog = Watchdog(clock)
                    if tier == "small":
                        def stalled():
                            intervals = (180,) if reason == "no_progress" else (15,) * 10
                            for interval in intervals:
                                clock.now += interval
                                watchdog.poll()

                        try:
                            control.dispatch("tool", stalled)
                        except WatchdogExpired as error:
                            raise QUALITY.ProposalError(error.reason) from error
                    return control.dispatch("model", lambda: QUALITY.Candidate("fixture", "recovered"))

                result = quality_run(propose)
                feedback = f"execution: {reason}"
                self.assertEqual(attempts, [("small", 1, None), ("small", 2, feedback),
                                            ("medium", 3, feedback)])
                self.assertEqual(result.status, "passed")
                self.assertIsNone(control.stop_reason)
                self.assertEqual(control.calls, {"model": 1, "tool": 2})

    def test_manual_stop_preserves_committed_branch_and_project_kb(self):
        kb_source = subprocess.check_output(
            ["git", "show", "143e16e13cb4b007c336607804d14c983600bbea:kb/fixture.py"], cwd=ROOT,
        )
        kb = {"__name__": "t17_pinned_fixture"}
        exec(compile(kb_source, "143e16e13cb4b007c336607804d14c983600bbea:kb/fixture.py", "exec"), kb)

        with TemporaryDirectory(prefix=".t16-", dir=ROOT) as directory:
            scratch = Path(directory)
            repo = CalculatorRepo(scratch)
            repo.seed_calculator()
            a = repo.tasks["A"].commit
            summary = "Four calculator operations"
            database = scratch / "kb.sqlite"
            with open_kb(database) as db:
                db.execute("""CREATE TABLE kb_runs (project, id, task, summary, files,
                           passed, cost, trace_ids, PRIMARY KEY (project, id))""")
                db.executemany("INSERT INTO kb_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
                    ("calculator", "run-a", "Operations", summary,
                     json.dumps(["calculator.py"]), 1, "0", "[]"),
                    ("other", "run-a", "Unrelated", "Other project", "[]", 1, "0", "[]"),
                ])
            control = RunControl(model_limit=2, tool_limit=2)
            actions = []

            def active_tool():
                actions.append("started")
                control.stop()
                try:
                    control.checkpoint()
                finally:
                    actions.append("released")
                self.fail("Tool continued after its cancellation checkpoint")

            def propose(tier, attempt, feedback):
                actions.append(tier)
                return control.dispatch("tool", active_tool)

            with self.assertRaises(RunStopped) as stopped:
                quality_run(propose)
            self.assertEqual(stopped.exception.reason, "user")
            self.assertEqual(actions, ["small", "started", "released"])
            self.assertEqual(control.calls, {"model": 0, "tool": 1})
            with self.assertRaises(RunStopped):
                control.dispatch("model", lambda: self.fail("Queued work started"))
            self.assertEqual(repo.git("rev-parse", "candidate-A"), a)
            self.assertIn("def divide", repo.git("show", "candidate-A:calculator.py"))
            self.assertEqual(repo.git("rev-parse", "simulated-target"), repo.base)
            with open_kb(database) as db:
                adapter = SQLiteReadAdapter(db)
                self.assertEqual(kb["read_run"](adapter, "calculator", "run-a"),
                                 ("Operations", summary, '["calculator.py"]', 1, "0", "[]"))
                self.assertEqual(kb["read_run"](adapter, "other", "run-a")[1], "Other project")
                self.assertIsNone(kb["read_run"](adapter, "missing", "run-a"))
        self.assertFalse(scratch.exists())


@contextmanager
def open_kb(path):
    with closing(sqlite3.connect(path)) as db, db:
        yield db


class SQLiteReadAdapter:
    def __init__(self, db):
        self.db = db

    def execute(self, query, params):
        return self.db.execute(query.replace("%s", "?"), params)
