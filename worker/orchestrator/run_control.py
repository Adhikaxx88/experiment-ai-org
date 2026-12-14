"""Worker's private client for the API run lease, separate from Broker action liveness."""
import http.client
import json
from dataclasses import dataclass
from uuid import UUID


class LeaseLost(Exception):
    pass


@dataclass(frozen=True)
class RunLease:
    run: UUID
    generation: int
    case: dict


class RunControl:
    def __init__(self, address, grant):
        self.address = address
        self._grant = grant
        self._session = None

    def _post(self, path, token, headers=None):
        conn = http.client.HTTPConnection(self.address, timeout=5)
        try:
            conn.request("POST", path, headers={"Authorization": "Bearer "+token, **(headers or {})})
            response = conn.getresponse()
            raw = response.read(262145)
            if len(raw) > 262144:
                raise ValueError("control response too large")
            return response.status, json.loads(raw or b"{}")
        finally:
            conn.close()

    def _request(self, path, headers=None):
        if self._session is None:
            code, body = self._post("/api/v1/session", self._grant)
            if code != 201:
                raise PermissionError("worker session denied")
            self._session = body["token"]
        status, body = self._post(path, self._session, headers)
        if status == 401:
            self._session = None
        return status, body

    def claim(self):
        code, body = self._request("/api/v1/claims")
        if code == 409:
            return None
        if code != 200 or type(body.get("generation")) is not int or body["generation"] < 1:
            raise LeaseLost("run claim unavailable")
        return RunLease(UUID(body["run_id"]), body["generation"], body["case"])

    def heartbeat(self, lease):
        path = f"/api/v1/runs/{lease.run}/heartbeat"
        code, body = self._request(path, {"Lease-Generation": str(lease.generation)})
        if code != 200:
            raise LeaseLost("generation rejected or heartbeat unavailable")
        return body["status"]

    def complete_release(self, lease, task, action, receipt):
        status, result = self._request(
            f"/api/v1/runs/{lease.run}/release-completion/{UUID(action)}",
            {"Lease-Generation": str(lease.generation), "Task-ID": str(UUID(task)),
             "Release-Receipt": str(UUID(receipt))})
        if status != 200 or result != {"state":"SUCCEEDED","task_id":task,"receipt_id":receipt}:
            raise LeaseLost("product release completion requires reconciliation")
