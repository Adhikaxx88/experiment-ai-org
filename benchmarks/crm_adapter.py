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
from benchmarks.crm_source import REVISION


def load_case(checkout, name):
    content = subprocess.check_output(["git", "-C", str(checkout), "show", REVISION + ":src/tasks/retail.yaml"])
    tasks = [task for task in yaml.safe_load(content)["tasks"] if task["id"] == name]
    if len(tasks) != 1:
        raise ValueError("unknown retail case")
    return tasks[0]


def provision(db, checkout, native_modules, api, token, project, owner, name, account, seed, trial, limit):
    task = load_case(checkout, name)
    identity = dict(case=name, account=account, seed=seed, trial=trial, max_requests=limit,
                    revision=REVISION, project=project, owner=owner)
    key = "crm-" + fingerprint(identity)
    case = dict(schema_version="1.0", case_id=key, owner=owner, domain="crm-retail", goal=task["instruction"].strip(),
                risk="consequential", scope={"project": project, "resources": [key]}, input_refs=[],
                limits={"business_cents": 0, "max_requests": limit},
                success_criteria=["Complete the customer request under the retail business rules."],
                evidence=["receipt", "read_back"])
    from benchmarks.crm_native import native
    sys.path.insert(0, str(native_modules))
    state = native({"mode": "reset", "initial_state": task.get("initial_state") or {}})
    if account not in state["customers"]:
        raise ValueError("unknown synthetic customer")
    run = submit(api, token, case)
    with db.transaction():
        db.execute("""INSERT INTO public.crm_trials(project_id,run_id,resource,account,case_id,seed,revision,initial_state,state)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb) ON CONFLICT DO NOTHING""",
                   (UUID(project), UUID(run), key, account, name, seed, REVISION, json.dumps(state), json.dumps(state)))
        row = db.execute("""SELECT initial_state,account,case_id,revision FROM public.crm_trials
                            WHERE project_id=%s AND run_id=%s AND resource=%s""",(UUID(project), UUID(run), key)).fetchone()
        if row != (state, account, name, REVISION):
            raise ValueError("existing trial binding differs")
    return dict(identity=identity, run_id=run, resource=key)


def grade(task, state, calls, uncertain=False):
    from harness import grading
    from harness.tools.state_validation import validate_state, validate_forbidden
    successful = [call for call in calls if call["ok"]]
    names = [call["name"] for call in successful]
    if uncertain or task.get("expected_response_semantic"):
        return {"validity": "INVALID", "native_success": None,
                "error": "unreconciled action" if uncertain else "native semantic judge evidence unavailable"}
    checks = {"action_pass": grading.compute_action_pass(task.get("expected_actions", []), names)}
    if task.get("expected_args"):
        checks["args_passed"] = grading.match_expected_args(successful, task["expected_args"], task.get("expected_args_mode", "any"))[0]
    if task.get("expected_order"):
        checks["order_passed"] = grading.check_order(names, task["expected_order"], mode=task.get("expected_order_mode", "exact"))[0]
    if task.get("expected_state"):
        checks["state_passed"] = validate_state(state, task["expected_state"])[0]
    if task.get("forbidden_state"):
        checks["collateral_passed"] = validate_forbidden(state, task["forbidden_state"])[0]
    if task.get("forbidden_actions") or task.get("forbidden_args"):
        checks["forbidden_passed"] = grading.check_forbidden(calls, forbidden_actions=task.get("forbidden_actions") or [],
                                                           forbidden_args=task.get("forbidden_args") or {})[0]
    return {"validity": "VALID", "native_success": grading.compute_task_success(error=None, **checks), "checks": checks}
