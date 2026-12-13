"""Run one scheduling wave against a trusted binding of Broker actions to tasks."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import http.client
import json
from uuid import UUID
from threading import Event, Thread

from worker.orchestrator.checkpoint import Checkpoint, Lease


@dataclass(frozen=True)
class BoundAction:
    address: str
    headers: dict[str, str] = field(repr=False)
    action: dict = field(repr=False)

    def signal(self, run: UUID, lease: Lease, cancel: bool):
        path = "/internal/v1/cancel-task" if cancel else "/internal/v1/heartbeat"
        data = {"run_id": str(run), "task_id": lease.task_id, "idempotency_key": lease.task_id}
        conn = http.client.HTTPConnection(self.address, timeout=2)
        try:
            conn.request("POST", path, json.dumps(data).encode(), {
                "Authorization": self.headers["Authorization"], "Content-Type": "application/json"})
            conn.getresponse().read(1024)
        finally:
            conn.close()

    def supervised(self, checkpoint: Checkpoint, run: UUID, lease: Lease):
        stopped = Event()
        def report():
            while not stopped.wait(5):
                try:
                    self.signal(run, lease, checkpoint.cancelled(run))
                except (OSError, http.client.HTTPException):
                    # Independent supervisor uses persisted deadlines if contact is lost.
                    continue
        thread = Thread(target=report, daemon=True)
        thread.start()
        try:
            return self.send(run, lease)
        finally:
            stopped.set()
            thread.join(timeout=3)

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
                return "WAITING_APPROVAL", None
            if response.status == 200 and body.get("state") == "COMPLETED":
                return "SUCCEEDED", str(UUID(body["receipt_id"]))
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
