"""Run one scheduling wave against a trusted binding of Broker actions to tasks."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import http.client
import json
from uuid import UUID
from typing import Callable
from threading import Event, Thread
from contextlib import contextmanager

from worker.orchestrator.checkpoint import Checkpoint, Lease


@dataclass(frozen=True)
class BoundAction:
    address: str
    headers: dict[str, str] = field(repr=False)
    action: dict = field(repr=False)

    release_completion: Callable | None = field(default=None, repr=False)

    before_dispatch: Callable | None = field(default=None, repr=False)

    def supervised(self, checkpoint: Checkpoint, run: UUID, lease: Lease):
        with report_liveness(self.address, self.headers, {
                "run_id": str(run), "task_id": lease.task_id, "idempotency_key": lease.task_id},
                lambda: checkpoint.cancelled(run)):
            if self.before_dispatch:
                self.before_dispatch()
                if not checkpoint.live_dispatch(run, lease):
                    return 'NEEDS_REVIEW', None
            return self.send(run, lease)

    def send(self, run: UUID, lease: Lease) -> tuple[str, str | None]:
        expected = {"run_id": str(run), "task_id": lease.task_id, "actor": lease.assignment["actor"]}
        if any(self.action.get(key) != value for key, value in expected.items()):
            raise ValueError("authorized action binding mismatch")
        action = {**self.action, "idempotency_key": lease.task_id}
        conn = http.client.HTTPConnection(self.address, timeout=75)
        try:
            conn.request("POST", "/internal/v1/actions", json.dumps(action).encode(),
                         {**self.headers, "Content-Type": "application/json"})
            response = conn.getresponse()
            raw = response.read(262145)
            if response.status in (401, 403):
                return "DENIED", None
            if response.status == 429:
                return "QUOTA_EXHAUSTED", None
            if len(raw) > 262144:
                return "NEEDS_REVIEW", None
            body = json.loads(raw)
            if response.status == 202 and body.get("state") == "WAITING_APPROVAL":
                return "WAITING_APPROVAL", str(UUID(body["action_id"]))
            if response.status == 200 and body.get("state") == "COMPLETED":
                receipt = str(UUID(body["receipt_id"]))
                if self.release_completion:
                    self.release_completion(lease.task_id, str(UUID(body["action_id"])), receipt)
                return "SUCCEEDED", receipt
            return "NEEDS_REVIEW", None
        finally:
            conn.close()


def run_wave(checkpoint: Checkpoint, run: UUID, resolve, workers: int) -> int:
    if not 1 <= workers <= 128:
        raise ValueError("invalid worker pool size")

    def execute(lease):
        try:
            action = resolve(lease)
        except Exception:
            # No dispatch marker or external call: bounded lease recovery is safe.
            return
        if not checkpoint.dispatch(run, lease):
            return
        try:
            if isinstance(action, BoundAction):
                state, receipt = action.supervised(checkpoint, run, lease)
            else:
                state, receipt = action.send(run, lease)
        except Exception:
            state, receipt = "NEEDS_REVIEW", None
        if state == "WAITING_APPROVAL":
            checkpoint.finish(run, lease, state, action_id=receipt)
        else:
            checkpoint.finish(run, lease, state, receipt)

    leases = []
    for _ in range(workers):
        lease = checkpoint.claim(run)
        if lease is None:
            break
        leases.append(lease)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(execute, leases))
    return len(leases)


@contextmanager
def report_liveness(address, headers, action, cancelled):
    stopped = Event()
    data = json.dumps({key: action[key] for key in ("run_id", "task_id", "idempotency_key")}).encode()
    def report():
        while not stopped.wait(5):
            conn = http.client.HTTPConnection(address, timeout=2)
            try:
                path = "/internal/v1/cancel-task" if cancelled() else "/internal/v1/heartbeat"
                conn.request("POST", path, data, {
                    "Authorization": headers["Authorization"], "Content-Type": "application/json"})
                conn.getresponse().read(1024)
            except (OSError, http.client.HTTPException):
                continue
            finally:
                conn.close()
    thread = Thread(target=report, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join(timeout=3)
