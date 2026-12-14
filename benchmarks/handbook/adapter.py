"""Operator entry point for a pinned HANDBOOK trial and scoped SOP preparation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from uuid import UUID

from benchmarks.adapter import fingerprint, submit
from benchmarks.evaluation.provenance import receipt_provenance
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


def ingest_sop(db, checkout, files, spec):
    binding = spec["binding"]
    action = binding["action"]
    text, digest = sop(checkout,files,spec["sop"])
    key = fingerprint([spec["revision"],spec["sop"],digest,spec["document_id"],spec["expires_at"]])
    if (action["tool"] != "kb.put" or action["run_id"] != spec["run_id"] or action["resource"] != spec["resource"]
            or action["actor"] != spec["actor"] or action["args"]["input_refs"] != [key]):
        raise ValueError("SOP write binding mismatch")
    scope = (UUID(spec["project"]),UUID(spec["run_id"]),spec["resource"],[key])
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(key,))
        row = db.execute("""SELECT content::jsonb FROM public.broker_inputs WHERE project_id=%s AND run_id=%s
             AND resource=%s AND refs=%s AND tool='kb.put' AND operation='kb.put'""",scope).fetchone()
        if not row:
            staged = stage_sop(checkout,files,spec["sop"],spec["broker_binary"],spec["tenant"],
                               spec["project"],spec["resource"],spec["actor"])
            body = {"document_id":str(UUID(spec["document_id"])),"expected_version":0,"upload_id":staged["upload_id"],
                    "source":spec["sop"],"expires_at":spec["expires_at"]}
            db.execute("""INSERT INTO public.broker_inputs(project_id,run_id,resource,refs,tool,operation,content,expires_at)
                          VALUES(%s,%s,%s,%s,'kb.put','kb.put',%s,clock_timestamp()+interval '30 minutes')""",
                       (*scope,json.dumps(body)))
        elif row[0]["document_id"] != spec["document_id"] or row[0]["source"] != spec["sop"]:
            raise ValueError("existing input belongs to a different SOP")
    result = invoke(spec["broker"],binding)
    if result.get("state") != "COMPLETED" or not result.get("receipt_id"):
        raise RuntimeError("SOP ingestion requires a verified Broker receipt")
    saved = db.execute("""SELECT v.checksum FROM public.kb_versions v JOIN public.receipts r USING(action_id)
          WHERE v.tenant_id=%s AND v.project_id=%s AND v.resource=%s AND v.document_id=%s AND r.run_id=%s
          AND r.action_id=%s""",(UUID(spec["tenant"]),scope[0],scope[2],UUID(spec["document_id"]),scope[1],
                                  UUID(result["action_id"]))).fetchone()
    if not saved or saved[0] != hashlib.sha256(text.encode()).hexdigest():
        raise ValueError("persisted SOP checksum differs")
    return {"document_id":spec["document_id"],"source_checksum":digest,"receipt_id":result["receipt_id"]}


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
    parser.add_argument("mode",choices=("submit","stage-sop","ingest-sop","retrieve-sop","inspect","verify-snapshot","grade"))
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
    elif args.mode == "grade":
        import psycopg
        from benchmarks.handbook.verifier import verify
        scope = (UUID(spec["project"]),UUID(spec["run_id"]),spec["resource"])
        with psycopg.connect() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            row = db.execute("""SELECT task_name,revision,initial_state,state FROM public.office_trials
                              WHERE project_id=%s AND run_id=%s AND resource=%s""",scope).fetchone()
            if not row or row[:2] != (spec["task"],revision) or row[2] != initial(args.checkout,files):
                raise ValueError("trial differs from pinned official case")
            decisions = db.execute("""SELECT d.state,r.receipt_ref FROM public.broker_dispatch d
              JOIN public.broker_inputs i ON i.id=d.input_id LEFT JOIN public.receipts r USING(action_id)
              WHERE d.project_id=%s AND d.run_id=%s AND i.resource=%s AND i.operation='office.native'
              ORDER BY d.created_at,d.action_id""",scope).fetchall()
            proof = receipt_provenance(db,*scope[:2],[ref for _,ref in decisions if ref])
        if not proof or not decisions or any(status!="COMPLETED" or not ref for status,ref in decisions):
            output = {"validity":"INVALID","native_reward":None,"strict_pass":None,
                      "evaluator_errors":["missing or unresolved office receipts"]}
        else:
            output = verify(args.checkout,files,row[3],spec["verifier_image"])
        output.update(provenance=proof,task=spec["task"],revision=revision,mode="broker_trial",run_id=spec["run_id"],
                      evidence=[ref for _,ref in decisions if ref],initial_digest=fingerprint(row[2]),
                      final_digest=fingerprint(row[3]),mail_unchanged=row[2]["google_mail"]==row[3]["google_mail"],
                      jira_unchanged=row[2]["jira"]==row[3]["jira"])
    elif args.mode == "verify-snapshot":
        from benchmarks.handbook.verifier import verify
        checkpoint = initial(args.checkout,files)
        final = json.loads(Path(spec["snapshot"]).read_text())
        if final.keys() != checkpoint.keys():
            raise ValueError("final snapshot must include each initial service")
        output = verify(args.checkout,files,final,spec["verifier_image"])
        output.update(task=spec["task"],revision=revision,mode="offline_snapshot",
                      initial_digest=fingerprint(checkpoint),final_digest=fingerprint(final),
                      mail_unchanged=final["google_mail"]==checkpoint["google_mail"],
                      jira_unchanged=final["jira"]==checkpoint["jira"])
    elif args.mode == "stage-sop":
        output = stage_sop(args.checkout,files,spec["sop"],spec["broker_binary"],spec["tenant"],
                           spec["project"],spec["resource"],spec["actor"])
    elif args.mode == "ingest-sop":
        import psycopg
        with psycopg.connect(autocommit=True) as db:
            output = ingest_sop(db,args.checkout,files,dict(spec,revision=revision))
    elif args.mode == "retrieve-sop":
        output = retrieve_sop(spec["broker"],spec["binding"],spec["run_id"],spec["resource"])
    else:
        identity,case = prepare(args.checkout,spec["task"],spec["project"],spec["owner"],spec["seed"],
                                spec["trial"],spec["max_requests"],revision)
        run = submit(spec["api"],os.environ["NUSA_BENCHMARK_SESSION"],case)
        import psycopg
        state = initial(args.checkout,files)
        reads = spec.get("allowed_reads",{})
        if not isinstance(reads,dict) or not all(k in {"office.mail.get","office.jira.get","office.calendar.get"} and isinstance(v,list) and all(isinstance(i,str) for i in v) for k,v in reads.items()):
            raise ValueError("invalid trial read scope")
        with psycopg.connect() as db:
            scope = (UUID(spec["project"]),UUID(run),case["case_id"])
            db.execute("""INSERT INTO public.office_trials(project_id,run_id,resource,task_name,revision,initial_state,state,allowed_reads)
                VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb) ON CONFLICT DO NOTHING""",
                (*scope,spec["task"],revision,json.dumps(state),json.dumps(state),json.dumps(reads)))
            row = db.execute("SELECT task_name,revision,initial_state,allowed_reads FROM public.office_trials WHERE project_id=%s AND run_id=%s AND resource=%s",scope).fetchone()
            if row != (spec["task"],revision,state,reads):
                raise ValueError("existing trial differs from the requested native inputs")
        output = {"identity":identity,"run_id":run,"resource":case["case_id"]}
    print(json.dumps(output,allow_nan=False))


if __name__ == "__main__":
    main()
