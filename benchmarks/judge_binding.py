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
        from benchmarks.evaluation.provenance import receipt_provenance
        if not row or not receipt_provenance(self.db,self.project,self.run,[str(receipt)]):
            raise ValueError("judge receipt readback failed")
        return result["output"], str(receipt)


def sealed_trace(db, checkout, scenario, manifest):
    """Rebuild evaluation inputs from scoped case, plan, communications and released artifact."""
    from benchmarks.marble_adapter import prepare
    ident = manifest["identity"]
    if ident["case"].split("-")[0] != scenario:
        raise ValueError("scenario does not match the trial")
    expected_identity, case = prepare(checkout, ident["case"], ident["project"], ident["owner"],
                                      ident["seed"], ident["configuration"], ident["trial"])
    if ident != expected_identity or case["case_id"] != manifest["case_id"]:
        raise ValueError("trial identity mismatch")
    scope = (UUID(ident["project"]), UUID(manifest["run_id"]))
    row = db.execute("SELECT payload FROM public.cases WHERE project_id=%s AND run_id=%s", scope).fetchone()
    if not row or row[0] != case:
        raise ValueError("case differs from its official public instructions")
    row = db.execute(
        """SELECT q.content, r.receipt_ref FROM public.quality_releases q
           JOIN public.broker_dispatch d USING(action_id) JOIN public.receipts r USING(action_id)
           WHERE q.project_id=%s AND q.run_id=%s AND q.action_id=%s AND d.state='COMPLETED'""",
        (*scope, UUID(manifest["release_action"]))).fetchone()
    if not row:
        raise ValueError("verified release receipt missing")
    result, release_receipt = row
    plans = db.execute(
        """SELECT p.plan, a.actor,r.receipt_ref FROM public.planner_outputs p
           JOIN public.broker_dispatch d USING(action_id) JOIN public.receipts r USING(action_id)
           JOIN public.action_requests a ON a.id=d.action_id
           WHERE d.project_id=%s AND d.run_id=%s AND d.state='COMPLETED' ORDER BY a.created_at,a.id""",
        scope).fetchall()
    if len(plans) != 1:
        raise ValueError("expected one verified planning action for the trial")
    plan, planner, plan_receipt = plans[0]
    messages = db.execute(
        """SELECT m.sender,m.receiver,m.context_text,r.receipt_ref FROM public.agent_messages m
           JOIN public.broker_dispatch d USING(action_id) JOIN public.receipts r USING(action_id)
           WHERE m.project_id=%s AND m.run_id=%s AND d.state='COMPLETED' ORDER BY d.created_at,m.message_id""",
        scope).fetchall()
    from benchmarks.evaluation.provenance import receipt_provenance
    receipts = [release_receipt, plan_receipt, *[m[3] for m in messages]]
    proof = receipt_provenance(db,*scope,receipts)
    if not proof:
        raise ValueError("trial receipt has no verified Evidence Store outcome")
    return dict(provenance=proof,project=ident["project"], run_id=manifest["run_id"], goal=case["goal"], result=result,
                rounds=[dict(summary=case["goal"], profiles=planner, tasks=plan, results=result,
                             communications=json.dumps([m[:3] for m in messages]) if messages else "")],
                evidence=[release_receipt, plan_receipt, *[m[3] for m in messages]])
