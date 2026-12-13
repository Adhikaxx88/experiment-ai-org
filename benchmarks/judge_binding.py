"""Run sealed evaluator requests through IAM, quota, policy and the Codex Gateway."""
import json
from uuid import UUID

from benchmarks.adapter import fingerprint
from worker.release.quality_cli import invoke


class BoundJudge:
    def __init__(self, db, directory, address, project, run, actor):
        self.db, self.directory, self.address = db, directory, address
        self.project, self.run, self.actor = UUID(project), UUID(run), actor

    def __call__(self, prompt):
        key = fingerprint(prompt)
        entry = json.loads((self.directory / (key + ".json")).read_text())
        action = entry["action"]
        if (UUID(action["run_id"]) != self.run or action["actor"] != self.actor
                or action["tool"] != "model.generate" or action["args"]["input_refs"] != [key]):
            raise ValueError("judge action binding mismatch")
        params = (self.project, self.run, action["tool"], action["resource"], [key])
        row = self.db.execute(
            """SELECT content FROM public.broker_inputs WHERE project_id=%s AND run_id=%s
               AND tool=%s AND resource=%s AND refs=%s AND operation='model.generate'
               AND expires_at>clock_timestamp()""", params).fetchone()
        if not row or row[0] != prompt:
            raise ValueError("official judge prompt has no matching approved input")
        result = invoke(self.address, entry)
        if result.get("state") != "COMPLETED" or not result.get("output"):
            raise ValueError("judge action incomplete; reconcile before reusing this trial")
        receipt = UUID(result["receipt_id"])
        row = self.db.execute(
            """SELECT 1 FROM public.broker_dispatch d JOIN public.receipts r USING(action_id)
               JOIN public.action_requests a ON a.id=d.action_id JOIN public.broker_inputs i ON i.id=d.input_id
               WHERE d.project_id=%s AND d.run_id=%s AND d.action_id=%s AND d.receipt_id=%s
               AND d.state='COMPLETED' AND a.actor=%s AND i.content=%s AND i.operation='model.generate'""",
            (self.project, self.run, UUID(result["action_id"]), receipt, self.actor, prompt)).fetchone()
        if not row:
            raise ValueError("judge receipt readback failed")
        return result["output"], str(receipt)
