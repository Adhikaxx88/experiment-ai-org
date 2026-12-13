"""Run one scheduling wave against a trusted binding of Broker actions to tasks."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import http.client
import json
from uuid import UUID

from worker.orchestrator.checkpoint import Checkpoint, Lease


@dataclass(frozen=True)
class BoundAction:
    address: str
    headers: dict[str, str] = field(repr=False)
    action: dict = field(repr=False)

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
