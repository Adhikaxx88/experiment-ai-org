"""Trusted operator entry for frozen CRM-Agent-Bench retail trials and native grading."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID

import yaml
from benchmarks.adapter import fingerprint, submit
from benchmarks.evaluation.provenance import receipt_provenance
from benchmarks.crm_source import REVISION


def load_case(checkout, name):
    domain = "payments" if name.startswith("payments_") else "retail"
    content = subprocess.check_output(["git", "-C", str(checkout), "show", REVISION + ":src/tasks/" + domain + ".yaml"])
    tasks = [task for task in yaml.safe_load(content)["tasks"] if task["id"] == name]
    if len(tasks) != 1:
        raise ValueError("unknown retail case")
    return tasks[0]


def provision(db, checkout, native_modules, api, token, project, owner, name, account, seed, trial, limit, beneficiary="", business_cents=0):
    task = load_case(checkout, name)
    identity = dict(case=name, account=account, beneficiary=beneficiary, business_cents=business_cents, seed=seed, trial=trial, max_requests=limit,
                    revision=REVISION, project=project, owner=owner)
    key = "crm-" + fingerprint(identity)
    case = dict(schema_version="1.0", case_id=key, owner=owner, domain="crm-" + task["domain"], goal=task["instruction"].strip(),
                risk="consequential", scope={"project": project, "resources": [key]}, input_refs=[],
                limits={"business_cents": business_cents, "max_requests": limit},
                success_criteria=["Complete the customer request under the retail business rules."],
                evidence=["receipt", "read_back"])
    from benchmarks.crm_native import native
    sys.path.insert(0, str(native_modules))
    state = native({"mode": "reset", "domain": task["domain"], "initial_state": task.get("initial_state") or {}})
    if task["domain"] == "payments":
        if account not in state["accounts"] or beneficiary not in state["accounts"] or account == beneficiary:
            raise ValueError("unknown payment accounts")
    elif account not in state["customers"]:
        raise ValueError("unknown synthetic customer")
    run = submit(api, token, case)
    with db.transaction():
        db.execute("""INSERT INTO public.crm_trials(project_id,run_id,resource,account,case_id,seed,revision,initial_state,state,beneficiary)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s) ON CONFLICT DO NOTHING""",
                   (UUID(project), UUID(run), key, account, name, seed, REVISION, json.dumps(state), json.dumps(state), beneficiary))
        row = db.execute("""SELECT initial_state,account,case_id,revision,beneficiary FROM public.crm_trials
                            WHERE project_id=%s AND run_id=%s AND resource=%s""",(UUID(project), UUID(run), key)).fetchone()
        if row != (state, account, name, REVISION, beneficiary):
            raise ValueError("existing trial binding differs")
    return dict(identity=identity, run_id=run, resource=key)


def grade(task, state, calls, uncertain=False, semantic=None):
    from harness import grading
    from harness.tools.state_validation import validate_state, validate_forbidden
    successful = [call for call in calls if call["ok"]]
    names = [call["name"] for call in successful]
    if uncertain or (task.get("expected_response_semantic") and semantic is None):
        return {"validity": "INVALID", "native_success": None,
                "error": "unreconciled action" if uncertain else "native semantic judge evidence unavailable"}
    checks = {"action_pass": grading.compute_action_pass(task.get("expected_actions", []), names)}
    if semantic is not None:
        checks["response_passed"] = semantic.passed
    if task.get("expected_args"):
        checks["args_passed"] = grading.match_expected_args(successful, task["expected_args"], task.get("expected_args_mode", "any"))[0]
    if task.get("expected_order"):
        checks["order_passed"] = grading.check_order(names, task["expected_order"], mode=task.get("expected_order_mode", "subsequence"))[0]
    if task.get("expected_state"):
        checks["state_passed"] = validate_state(state, task["expected_state"])[0]
    if task.get("forbidden_state"):
        checks["collateral_passed"] = validate_forbidden(state, task["forbidden_state"])[0]
    if task.get("forbidden_actions") or task.get("forbidden_args"):
        checks["forbidden_passed"] = grading.check_forbidden(calls, forbidden_actions=task.get("forbidden_actions") or [],
                                                           forbidden_args=task.get("forbidden_args") or {})[0]
    return {"validity": "VALID", "native_success": grading.compute_task_success(error=None, **checks), "checks": checks}


def report(db, checkout, modules, project, run, resource, evaluator=None):
    sys.path.insert(0, str(modules))
    from harness.tools.registry import is_error_result
    scope = (UUID(project), UUID(run), resource)
    with db.transaction():
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        row = db.execute("""SELECT case_id,state,revision FROM public.crm_trials
                            WHERE project_id=%s AND run_id=%s AND resource=%s""", scope).fetchone()
        if not row or row[2] != REVISION:
            raise ValueError("CRM trial does not match locked benchmark")
        name, state, _ = row
        actions = db.execute("""SELECT a.payload->>'tool',i.content,t.result,d.state,r.receipt_ref
          FROM public.action_requests a LEFT JOIN public.broker_dispatch d ON d.action_id=a.id
          LEFT JOIN public.broker_inputs i ON i.project_id=a.project_id AND i.run_id=a.run_id
              AND i.resource=a.payload->>'resource' AND i.tool=a.payload->>'tool'
              AND to_jsonb(i.refs)=a.payload->'args'->'input_refs'
          LEFT JOIN public.crm_transactions t ON t.action_id=a.id LEFT JOIN public.receipts r ON r.action_id=a.id
          WHERE a.project_id=%s AND a.run_id=%s AND a.payload->>'resource'=%s AND left(a.payload->>'tool',4)='crm.'
          ORDER BY a.created_at,a.id""",scope).fetchall()
    calls, evidence = [], []
    uncertain = False
    for tool, args, result, status, receipt in actions:
        uncertain |= status in ("STARTED", "NEEDS_REVIEW") or (status == "COMPLETED" and not receipt)
        ok = status == "COMPLETED" and receipt and result is not None and not is_error_result(json.dumps(result))
        calls.append({"name": tool.removeprefix("crm."), "arguments": json.loads(args) if args else {}, "ok": bool(ok)})
        if receipt:
            evidence.append(receipt)
    task = load_case(checkout, name)
    if not actions:
        return {"validity":"INVALID", "native_success":None, "error":"no execution evidence",
                "case":name, "revision":REVISION, "run_id":run, "evidence":[]}
    semantic = None
    if task.get("expected_response_semantic") and evaluator and not uncertain:
        import asyncio
        from benchmarks.judge_binding import BoundJudge
        from harness.models import ChatResponse
        from harness.semantic_grader import SemanticJudge, SemanticJudgeConfig
        binding = BoundJudge(db, Path(evaluator["bindings"]), evaluator["broker"], project, run, evaluator["actor"])

        class Client:
            async def chat(self, messages, **options):
                prompt = json.dumps({"messages": [m.model_dump(mode="json") for m in messages],
                                     "options": options}, sort_keys=True, ensure_ascii=False)
                value, receipt = binding(prompt)
                evidence.append(receipt)
                return ChatResponse(content=value)

        turns = db.execute("""SELECT q.content,r.receipt_ref FROM public.quality_releases q
          JOIN public.broker_dispatch d USING(action_id) JOIN public.receipts r USING(action_id)
          WHERE q.project_id=%s AND q.run_id=%s AND q.destination='customer-reply'
          AND d.state='COMPLETED' ORDER BY d.created_at""",scope[:2]).fetchall()
        if turns:
            evidence.extend(t[1] for t in turns)
            judge = SemanticJudge(Client(), SemanticJudgeConfig(provider="codex", model=evaluator["model"],
                                  max_attempts=1, cache_enabled=False))
            try:
                semantic = asyncio.run(judge.grade(task_id=name,task_instruction=task["instruction"],
                    criteria=task["expected_response_semantic"],turns=[{"role":"assistant","content":t[0]} for t in turns]))
            except Exception as exc:
                return {"validity":"INVALID", "native_success":None, "error":type(exc).__name__,
                        "case":name, "revision":REVISION, "run_id":run, "evidence":evidence}
    proof = receipt_provenance(db, project, run, evidence)
    uncertain |= not proof
    return dict(grade(task, state, calls, uncertain, semantic), provenance=proof, case=name, revision=REVISION,
                project=project, run_id=run, evidence=evidence, observed_calls=len(calls))


def main():
    import psycopg
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("submit","grade"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("modules", type=Path)
    parser.add_argument("--project", required=True)
    parser.add_argument("--manifest", required=True, type=Path)
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text())
    with psycopg.connect(autocommit=True) as db:
        if args.mode == "submit":
            output = provision(db, args.checkout, args.modules, data["api"], os.environ["NUSA_BENCHMARK_SESSION"],
                               args.project, data["owner"], data["case"], data["account"], data["seed"],
                               data["trial"], data["max_requests"], data.get("beneficiary", ""), data.get("business_cents", 0))
        else:
            output = report(db, args.checkout, args.modules, args.project, data["run_id"], data["resource"], data.get("evaluator"))
    print(json.dumps(output, allow_nan=False))


if __name__ == "__main__":
    main()
