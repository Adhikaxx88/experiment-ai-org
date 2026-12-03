import json
import unittest
from dataclasses import asdict
from uuid import UUID

from orchestrator.test_fixture import contracts
from orchestrator.scheduler import Completion, ExhaustedLarge, Job, Scheduler


RUN = UUID(int=100)
A, B, C, D, E = (UUID(int=n) for n in range(1, 6))


def job(task_id, files, *, depends_on=(), tier="small"):
    return Job(contracts.Subtask(task_id, RUN, f"Implement {task_id.int}",
                                 "Run the check", tier, depends_on), files)


class SchedulerTests(unittest.TestCase):
    def test_dependency_overlap_file_conflict_and_cap(self):
        scheduler = Scheduler(RUN, (
            job(A, ("calculator.py",)),
            job(B, ("test_calculator.py",), depends_on=(A,)),
            job(D, ("calculator.py",)),
            job(C, ("README.md",)),
            job(E, ("pyproject.toml",)),
        ))
        scheduler.step()
        self.assertEqual(scheduler.active, (A, C))
        self.assertEqual(
            {entry.task_id: entry.event for entry in scheduler.trace if entry.step == 1},
            {A: "started", B: "waiting_dependencies", C: "started",
             D: "waiting_files", E: "waiting_capacity"},
        )
        scheduler.step(Completion(A, passed=True))
        self.assertEqual(scheduler.active, (B, C))
        scheduler.step(Completion(C, passed=True))
        self.assertEqual(scheduler.active, (B, D))
        scheduler.step(Completion(B, passed=True), Completion(D, passed=True))
        self.assertEqual(scheduler.active, (E,))
        scheduler.step(Completion(E, passed=True))
        self.assertEqual(scheduler.active, ())
        self.show_trace(scheduler)

    def test_exhausted_large_becomes_new_task_and_does_not_release_child(self):
        scheduler = Scheduler(RUN, (
            job(A, ("calculator.py",), tier="large"),
            job(B, ("test_calculator.py",), depends_on=(A,)),
        ))
        scheduler.step()
        report = ExhaustedLarge(A, "Handle zero before calling the division helper")
        scheduler.step(report)
        original, child, followup = scheduler.subtasks
        self.assertEqual(original.status, "failed")
        self.assertEqual(child.status, "queued")
        self.assertNotIn(followup.id, (A, B))
        self.assertEqual(followup.run_id, RUN)
        self.assertEqual(followup.goal, report.followup_goal)
        self.assertEqual(followup.done_when, original.done_when)
        self.assertEqual(scheduler.active, (followup.id,))
        self.assertTrue(any(
            entry.event == "intake_exhausted_large" and entry.task_id == followup.id
            and entry.source_id == A for entry in scheduler.trace
        ))
        scheduler.step(report)
        self.assertEqual(len(scheduler.subtasks), 3)
        scheduler.step(Completion(followup.id, passed=True))
        self.assertEqual(scheduler.active, ())
        self.assertEqual(scheduler.subtasks[1].status, "queued")
        self.show_trace(scheduler)

    def test_failed_dependency_stays_blocked_and_small_cannot_report_exhausted_large(self):
        scheduler = Scheduler(RUN, (
            job(A, ("calculator.py",)),
            job(B, ("test_calculator.py",), depends_on=(A,)),
        ))
        scheduler.step()
        with self.assertRaises(ValueError):
            scheduler.step(ExhaustedLarge(A, "Try a different implementation"))
        self.assertEqual(scheduler.active, (A,))
        scheduler.step(Completion(A, passed=False))
        self.assertEqual(scheduler.active, ())
        self.assertEqual([task.status for task in scheduler.subtasks], ["failed", "queued"])

    def show_trace(self, scheduler):
        print(json.dumps([asdict(entry) for entry in scheduler.trace], default=str))
