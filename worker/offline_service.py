"""Bounded offline procurement worker. All protected execution remains at the Broker."""
import fcntl
import http.client
import json
import os
import sqlite3
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from uuid import UUID, uuid5
from worker.orchestrator.checkpoint import Checkpoint
from worker.orchestrator.task_plan import Agent, Plan

from worker.orchestrator.run_control import RunControl, RunLease, LeaseLost
from worker.service import HealthHandler, ready

TERMINAL = {"FAILED", "CANCELLED", "COMPLETED", "NEEDS_REVIEW", "QUOTA_EXHAUSTED", "DENY"}


class Runtime:
    def __init__(self, directory):
        self.checkpoint = Checkpoint(directory/"scheduler.db")
        self.db = sqlite3.connect(directory/"offline.db")
        self.db.execute("""CREATE TABLE IF NOT EXISTS active (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), run TEXT NOT NULL,
            generation INTEGER NOT NULL, action TEXT)""")
        self.control = RunControl(os.environ["CONTROL_ADDRESS"],os.environ["NUSA_WORKER_GRANT"])
        self.broker = os.environ["BROKER_ADDRESS"]

    def step(self):
        row = self.db.execute("SELECT run,generation,action FROM active").fetchone()
        if row is None:
            lease = self.control.claim()
            if lease is None:
                return
            task = dict(key="purchase",objective=lease.case["goal"],capability="orders",
                        done_when=["Verify the simulated order against its approved quote"],depends_on=[])
            self.checkpoint.install(lease.run, Plan(tasks=[task]), (Agent(actor="buyer",model_alias="small",capabilities={"orders"}),), 1)
            with self.db:
                self.db.execute("INSERT INTO active VALUES(1,?,?,NULL)",(str(lease.run),lease.generation))
            action = None
        else:
            lease, action = RunLease(UUID(row[0]),row[1],{}),row[2]
        try:
            status = self.control.heartbeat(lease)
        except LeaseLost:
            result = self.broker_step(lease,action,observe=True)
            if result["state"] in TERMINAL:
                self.record(lease,result)
            with self.db:
                self.db.execute("DELETE FROM active")
            raise
        result = self.broker_step(lease,action,observe=status in TERMINAL)
        if result["state"] in TERMINAL:
            result = self.broker_step(lease,action,observe=True)
        self.record(lease,result)

    def broker_step(self,lease,action,*,observe):
        conn = http.client.HTTPConnection(self.broker,timeout=10)
        try:
            data = dict(run_id=str(lease.run),generation=lease.generation,action_id=action or "",observe=observe)
            conn.request("POST","/internal/v1/offline/step",json.dumps(data),
                         {"Content-Type":"application/json","Authorization":"Bearer "+os.environ["NUSA_OFFLINE_TOKEN"]})
            response = conn.getresponse()
            raw = response.read(4097)
            if response.status != 200 or len(raw)>4096:
                raise RuntimeError("offline control unavailable")
            return json.loads(raw)
        finally:
            conn.close()
    def record(self,lease,result):
        state = {"COMPLETED":"SUCCEEDED","FAILED":"DENIED","CANCELLED":"CANCELLED",
                 "WAITING_APPROVAL":"WAITING_APPROVAL","NEEDS_REVIEW":"NEEDS_REVIEW"}.get(result["state"])
        if state is None:
            raise RuntimeError("unresolved Broker outcome")
        action = result.get("action_id")
        self.checkpoint.reconcile_offline(lease.run,uuid5(lease.run,"purchase"),state,action,result.get("receipt_id"))
        with self.db:
            if state=="WAITING_APPROVAL":
                self.db.execute("UPDATE active SET action=? WHERE singleton=1",(action,))
            else:
                self.db.execute("DELETE FROM active")


last_ok = 0.0


class OfflineHealth(HealthHandler):
    def _handle(self):
        if self.path == "/ready" and time.monotonic()-last_ok>20:
            self.send_error(503)
            return 503
        return super()._handle()


def consume(directory):
    global last_ok
    # Kernel releases the lock on SIGKILL. Shared-volume replicas cannot
    # concurrently consume the same durable local generation.
    with (directory/"consumer.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        runtime = Runtime(directory)
        while True:
            try:
                runtime.step()
                last_ok=time.monotonic()
            except (LeaseLost,PermissionError,OSError,ValueError,RuntimeError,http.client.HTTPException):
                pass
            time.sleep(1)


if __name__ == "__main__":
    thread=threading.Thread(target=consume,args=(Path("/checkpoints"),),daemon=True)
    thread.start()
    with ThreadingHTTPServer(("127.0.0.1",int(os.environ["PORT"])),OfflineHealth) as server:
        server.serve_forever()
