import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from worker.orchestrator.checkpoint import Checkpoint
from worker.orchestrator.dispatch import run_wave
from worker.orchestrator.task_plan import Agent, Plan, ProposalTask


class DurableScheduleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "scheduler.db"
        self.db = Checkpoint(self.path)
        self.run = uuid4()
        tasks = tuple(ProposalTask(key=k, objective=k, done_when=("artifact verified",),
                                   capability="records", depends_on=deps)
                      for k, deps in (("a", ()), ("b", ()), ("c", ("a", "b"))))
        self.db.install(self.run, Plan(tasks=tasks),
                        (Agent(actor="analyst", model_alias="small", capabilities={"records"}),), 2)

    def test_parallel_wave_and_restart(self):
        barrier = Barrier(2)
        calls = []
        class Adapter:
            def send(_, run, lease):
                calls.append(lease.task_id)
                if lease.assignment["task"]["key"] != "c":
                    barrier.wait(timeout=5)
                return "SUCCEEDED", str(uuid4())
        self.assertEqual(run_wave(self.db, self.run, lambda lease: Adapter(), 4), 2)
        restarted = Checkpoint(self.path)
        self.assertEqual(run_wave(restarted, self.run, lambda lease: Adapter(), 4), 1)
        self.assertEqual(run_wave(restarted, self.run, lambda lease: Adapter(), 4), 0)
        self.assertEqual(len(set(calls)), 3)
        self.assertEqual([e[2] for e in restarted.events(self.run)].count("SUCCEEDED"), 3)

    def test_concurrent_claims_and_expiry(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            leases = [x for x in pool.map(lambda _: self.db.claim(self.run), range(4)) if x]
        self.assertEqual(len(leases), 2)
        first, second = leases
        self.assertTrue(self.db.dispatch(self.run, first))
        with self.db.transaction() as db:
            db.execute("UPDATE jobs SET expires=unixepoch()-1 WHERE run=?", (str(self.run),))
        resumed = Checkpoint(self.path)
        retried = resumed.claim(self.run)
        self.assertEqual(retried.task_id, second.task_id)
        self.assertFalse(resumed.dispatch(self.run, second))
        self.assertIn("NEEDS_REVIEW", [e[2] for e in resumed.events(self.run)])
        resumed.cancel(self.run)
        self.assertFalse(resumed.dispatch(self.run, retried))
        self.assertIsNone(resumed.claim(self.run))

    def test_hold_binding_survives_restart_and_rejects_stale_write(self):
        lease = self.db.claim(self.run)
        self.assertTrue(self.db.dispatch(self.run, lease))
        action = str(uuid4())
        self.db.finish(self.run, lease, "WAITING_APPROVAL", action_id=action)
        reopened = Checkpoint(self.path)
        self.assertEqual(reopened.waiting(self.run), [(lease.task_id, action)])
        with self.assertRaises(ValueError):
            reopened.finish(self.run, lease, "WAITING_APPROVAL", action_id=str(uuid4()))
        self.assertEqual(reopened.waiting(self.run), [(lease.task_id, action)])
