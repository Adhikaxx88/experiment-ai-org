"""Operator entry point for a pinned HANDBOOK trial and scoped SOP preparation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from uuid import UUID

from benchmarks.adapter import fingerprint, submit
from benchmarks.handbook.bundle import initial, read, snapshot, sop, REVISION
from worker.release.quality_cli import invoke


def prepare(checkout, task, project, actor, seed, trial, requests, revision=REVISION):
    files = snapshot(checkout,task,revision)
    identity = dict(benchmark="HANDBOOK.md", task=task, revision=revision, project=project, owner=actor,
                    seed=seed, trial=trial, max_requests=requests)
    resource = "handbook-" + fingerprint(identity)
    goal = read(checkout,files,"instruction.md").decode().strip()
    if not 0 < len(goal) <= 4096:
        raise ValueError("task goal exceeds the API contract")
    case = dict(schema_version="1.0",case_id=resource,domain="office",owner=actor,goal=goal,
                scope={"project":project,"resources":[resource]},risk="consequential",input_refs=[],
                limits={"business_cents":0,"max_requests":requests},
                success_criteria=["Complete the authorized work according to the current SOP."],evidence=["receipt","read_back"])
    return identity, case


def stage_sop(checkout, files, name, service, tenant, project, resource, actor):
    text, source_digest = sop(checkout,files,name)
    data = text.encode()
    cmd = [service,"kb-stage",str(UUID(tenant)),str(UUID(project)),resource,actor]
    staged = json.loads(subprocess.check_output(cmd,input=data))
    if staged["checksum"] != hashlib.sha256(data).hexdigest():
        raise ValueError("staged SOP differs from the authorized document")
    return dict(upload_id=str(UUID(staged["upload_id"])),text_checksum=staged["checksum"],source_checksum=source_digest,
                source=name)


def retrieve_sop(broker, binding, run_id, resource):
    action = binding["action"]
    if action["tool"] not in ("kb.search","kb.get") or action["run_id"] != run_id or action["resource"] != resource:
        raise ValueError("SOP retrieval binding is outside the trial")
    result = invoke(broker,binding)
    if result.get("state") != "COMPLETED" or not result.get("receipt_id") or "output" not in result:
        raise RuntimeError("SOP retrieval has no completed receipt")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode",choices=("submit","stage-sop","retrieve-sop","inspect"))
    parser.add_argument("checkout",type=Path)
    parser.add_argument("manifest",type=Path)
    args = parser.parse_args()
    spec = json.loads(args.manifest.read_text())
    revision = spec.get("revision",REVISION)
    files = snapshot(args.checkout,spec["task"],revision)
    if args.mode == "inspect":
        state = initial(args.checkout,files)
        output = {"revision":revision,"calendar_events":len(state["google_calendar"]["events"]),
                  "rubric_count":len(json.loads(read(args.checkout,files,"tests/rubrics.json")))}
    elif args.mode == "stage-sop":
        output = stage_sop(args.checkout,files,spec["sop"],spec["broker_binary"],spec["tenant"],
                           spec["project"],spec["resource"],spec["actor"])
    elif args.mode == "retrieve-sop":
        output = retrieve_sop(spec["broker"],spec["binding"],spec["run_id"],spec["resource"])
    else:
        identity,case = prepare(args.checkout,spec["task"],spec["project"],spec["owner"],spec["seed"],
                                spec["trial"],spec["max_requests"],revision)
        run = submit(spec["api"],os.environ["NUSA_BENCHMARK_SESSION"],case)
        output = {"identity":identity,"run_id":run,"resource":case["case_id"]}
    print(json.dumps(output,allow_nan=False))


if __name__ == "__main__":
    main()
