"""Transactional scheduler checkpoints for workers sharing a private local volume."""
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from worker.orchestrator.task_plan import Agent, Plan, assign


@dataclass(frozen=True)
class Lease:
    task_id: str
    token: str
    assignment: dict


SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
 run TEXT PRIMARY KEY, snapshot TEXT NOT NULL, capacity INTEGER NOT NULL CHECK(capacity>0),
 cancelled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS jobs (
 run TEXT NOT NULL REFERENCES plans(run), id TEXT NOT NULL, key TEXT NOT NULL, assignment TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'READY', token TEXT, expires INTEGER, attempts INTEGER NOT NULL DEFAULT 0,
 receipt TEXT, PRIMARY KEY(run,id), UNIQUE(run,key));
CREATE TABLE IF NOT EXISTS broker_holds (
 run TEXT NOT NULL, task TEXT NOT NULL, action TEXT NOT NULL UNIQUE,
 PRIMARY KEY(run,task), FOREIGN KEY(run,task) REFERENCES jobs(run,id));
CREATE TABLE IF NOT EXISTS dependencies (
 run TEXT NOT NULL, child TEXT NOT NULL, parent TEXT NOT NULL,
 PRIMARY KEY(run,child,parent), FOREIGN KEY(run,child) REFERENCES jobs(run,key),
 FOREIGN KEY(run,parent) REFERENCES jobs(run,key));
CREATE TABLE IF NOT EXISTS progress (
 seq INTEGER PRIMARY KEY, run TEXT NOT NULL REFERENCES plans(run), task TEXT, state TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS job_progress AFTER UPDATE OF state ON jobs WHEN NEW.state<>OLD.state
BEGIN INSERT INTO progress(run,task,state) VALUES(NEW.run,NEW.id,NEW.state); END;
"""


class Checkpoint:
    def __init__(self, path: Path):
        self.path = path
        with self.transaction() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def install(self, run: UUID, plan: Plan, agents: tuple[Agent, ...], capacity: int):
        if not 1 <= capacity <= 128:
            raise ValueError("invalid concurrency")
        assignments = assign(run, plan, agents)
        snapshot = json.dumps([a.model_dump(mode="json") for a in assignments], sort_keys=True)
        with self.transaction() as db:
            existing = db.execute("SELECT snapshot,capacity FROM plans WHERE run=?", (str(run),)).fetchone()
            if existing:
                if existing != (snapshot, capacity):
                    raise ValueError("run already bound to a different plan")
                return
            db.execute("INSERT INTO plans(run,snapshot,capacity) VALUES(?,?,?)", (str(run), snapshot, capacity))
            db.executemany("INSERT INTO jobs(run,id,key,assignment) VALUES(?,?,?,?)",
                           [(str(run), str(a.task_id), a.task.key, a.model_dump_json()) for a in assignments])
            db.executemany("INSERT INTO dependencies VALUES(?,?,?)",
                           [(str(run), a.task.key, parent) for a in assignments for parent in a.task.depends_on])
            db.execute("INSERT INTO progress(run,state) VALUES(?,'PLANNED')", (str(run),))

    def installed(self, run: UUID) -> bool:
        with self.transaction() as db:
            return db.execute("SELECT 1 FROM plans WHERE run=?", (str(run),)).fetchone() is not None

    def claim(self, run: UUID, seconds: int = 90) -> Lease | None:
        if not 1 <= seconds <= 600:
            raise ValueError("invalid lease duration")
        run = str(run)
        with self.transaction() as db:
            db.execute("""UPDATE jobs SET state=CASE WHEN state='DISPATCHING' THEN 'NEEDS_REVIEW'
                         WHEN attempts>=2 THEN 'FAILED' ELSE 'READY' END,token=NULL,expires=NULL
                         WHERE run=? AND expires<=unixepoch() AND state IN ('LEASED','DISPATCHING')""", (run,))
            row = db.execute("""SELECT j.id,j.assignment FROM jobs j JOIN plans p ON p.run=j.run
                WHERE j.run=? AND j.state='READY' AND NOT p.cancelled
                AND (SELECT count(*) FROM jobs a WHERE a.run=j.run AND a.state IN
                    ('LEASED','DISPATCHING','NEEDS_REVIEW'))<p.capacity
                AND NOT EXISTS(SELECT 1 FROM dependencies d JOIN jobs parent ON
                    parent.run=d.run AND parent.key=d.parent WHERE d.run=j.run AND d.child=j.key
                    AND parent.state<>'SUCCEEDED') ORDER BY j.key LIMIT 1""", (run,)).fetchone()
            if not row:
                return None
            token = str(uuid4())
            db.execute("""UPDATE jobs SET state='LEASED',token=?,expires=unixepoch()+?,attempts=attempts+1
                         WHERE run=? AND id=?""", (token, seconds, run, row[0]))
            return Lease(row[0], token, json.loads(row[1]))

    def dispatch(self, run: UUID, lease: Lease) -> bool:
        with self.transaction() as db:
            return db.execute("""UPDATE jobs SET state='DISPATCHING' WHERE run=? AND id=? AND token=?
                AND state='LEASED' AND expires>unixepoch() AND EXISTS
                (SELECT 1 FROM plans WHERE run=? AND NOT cancelled)""",
                (str(run), lease.task_id, lease.token, str(run))).rowcount == 1

    def live_dispatch(self, run, lease):
        with self.transaction() as db:
            return bool(db.execute("""SELECT 1 FROM jobs j JOIN plans p USING(run)
                WHERE j.run=? AND j.id=? AND j.token=? AND j.state='DISPATCHING'
                AND j.expires>unixepoch() AND NOT p.cancelled""",
                (str(run),lease.task_id,lease.token)).fetchone())

    def upstream_receipts(self, run, child):
        with self.transaction() as db:
            return [(key,json.loads(assignment)["actor"],receipt) for key,assignment,receipt in
                    db.execute("""SELECT parent.key,parent.assignment,parent.receipt FROM dependencies dep
                        JOIN jobs parent ON parent.run=dep.run AND parent.key=dep.parent
                        WHERE dep.run=? AND dep.child=? ORDER BY parent.key""",(str(run),child))]

    def finish(self, run: UUID, lease: Lease, state: str, receipt: str | None = None, *, action_id: str | None = None):
        if state not in {"SUCCEEDED", "DENIED", "WAITING_APPROVAL", "QUOTA_EXHAUSTED", "NEEDS_REVIEW"}:
            raise ValueError("unknown execution state")
        if state == "SUCCEEDED":
            UUID(receipt or "")
        with self.transaction() as db:
            if state == "WAITING_APPROVAL":
                action = str(UUID(action_id or ""))
                db.execute("INSERT INTO broker_holds(run,task,action) VALUES(?,?,?) ON CONFLICT(run,task) DO NOTHING",
                           (str(run), lease.task_id, action))
                if db.execute("SELECT action FROM broker_holds WHERE run=? AND task=?",
                              (str(run), lease.task_id)).fetchone() != (action,):
                    raise ValueError("Broker action changed for waiting task")
            updated = db.execute("""UPDATE jobs SET state=?,receipt=?,token=NULL,expires=NULL
                WHERE run=? AND id=? AND token=? AND state='DISPATCHING' AND expires>unixepoch()""",
                (state, receipt, str(run), lease.task_id, lease.token)).rowcount
            if not updated:
                raise ValueError("stale task lease")

    def waiting(self, run: UUID):
        with self.transaction() as db:
            return db.execute("""SELECT j.id,h.action FROM jobs j LEFT JOIN broker_holds h
                              ON h.run=j.run AND h.task=j.id WHERE j.run=? AND j.state='WAITING_APPROVAL'
                              ORDER BY j.id""", (str(run),)).fetchall()

    def resume_approval(self, run: UUID, task_id: UUID):
        """Re-submit the same idempotent action; Broker rechecks the actual approval."""
        with self.transaction() as db:
            if db.execute("""UPDATE jobs SET state='READY' WHERE run=? AND id=?
                          AND state='WAITING_APPROVAL' AND EXISTS
                          (SELECT 1 FROM plans WHERE run=? AND NOT cancelled)""",
                          (str(run), str(task_id), str(run))).rowcount != 1:
                raise ValueError("task is not waiting for approval")

    def reconcile_offline(self, run: UUID, task: UUID, state: str, action_id, receipt):
        """Mirror the bounded Broker's authoritative read-back, without queueing dispatch."""
        if state not in {"SUCCEEDED","DENIED","CANCELLED","NEEDS_REVIEW","WAITING_APPROVAL"}:
            raise ValueError("unsupported reconciliation outcome")
        action = str(UUID(action_id)) if action_id else None
        receipt = str(UUID(receipt)) if receipt else None
        if (state == "SUCCEEDED" and not (receipt and action)) or (state == "WAITING_APPROVAL" and not action):
            raise ValueError("incomplete Broker evidence")
        with self.transaction() as db:
            row = db.execute("SELECT state,receipt FROM jobs WHERE run=? AND id=?",
                             (str(run),str(task))).fetchone()
            if not row:
                raise ValueError("missing task checkpoint")
            if action:
                db.execute("INSERT INTO broker_holds VALUES(?,?,?) ON CONFLICT(run,task) DO NOTHING",
                           (str(run),str(task),action))
                if db.execute("SELECT action FROM broker_holds WHERE run=? AND task=?",
                              (str(run),str(task))).fetchone() != (action,):
                    raise ValueError("changed Broker action identity")
            if row[0] in {"SUCCEEDED","DENIED","CANCELLED"} and row != (state,receipt):
                raise ValueError("conflicting terminal evidence")
            db.execute("UPDATE jobs SET state=?,receipt=?,expires=NULL,token=NULL WHERE run=? AND id=?",
                       (state,receipt,str(run),str(task)))

    def cancelled(self, run: UUID) -> bool:
        with self.transaction() as db:
            row = db.execute("SELECT cancelled FROM plans WHERE run=?", (str(run),)).fetchone()
            return bool(row and row[0])

    def cancel(self, run: UUID):
        with self.transaction() as db:
            db.execute("UPDATE plans SET cancelled=1 WHERE run=?", (str(run),))
            db.execute("""UPDATE jobs SET state='CANCELLED',token=NULL,expires=NULL
                       WHERE run=? AND state IN ('READY','LEASED','WAITING_APPROVAL')""", (str(run),))

    def events(self, run: UUID, after: int = 0):
        with self.transaction() as db:
            return db.execute("SELECT seq,task,state FROM progress WHERE run=? AND seq>? ORDER BY seq",
                              (str(run), after)).fetchall()
