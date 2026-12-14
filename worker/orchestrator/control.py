"""Operator entry point for one approved case on a worker's private volume."""
import argparse
import json
import os
from pathlib import Path
from uuid import UUID, uuid5
from datetime import datetime, timezone

from worker.orchestrator.checkpoint import Checkpoint
from worker.orchestrator.dispatch import BoundAction, report_liveness, run_wave
from worker.orchestrator.planner import compile_planner, submit_model_action
from worker.orchestrator.task_plan import Agent, Plan


def run_case(binding: dict, checkpoint: Checkpoint, address: str, *, control=None, run_lease=None):
    run = UUID(binding["run_id"])
    if run_lease is not None and (control is None or run_lease.run != run):
        raise ValueError('control lease belongs to another run')
    agents = tuple(Agent.model_validate(a) for a in binding["agents"])
    capacity = binding["concurrency"]

    def headers(entry):
        # Issued assertions are injected only at dispatch and never enter checkpoints.
        return {**entry["versions"], "Nusa-Grant": entry["grant"],
                "Authorization": "Bearer " + os.environ[entry["assertion_env"]]}

    def propose(run_id, slot="planning"):
        entry = binding[slot]
        action = entry["action"]
        if action["run_id"] != str(run_id):
            raise ValueError("planner action belongs to another run")
        auth_headers = headers(entry)
        with report_liveness(address, auth_headers, action, lambda: checkpoint.cancelled(run)):
            return submit_model_action(address, auth_headers, action)

    if not checkpoint.installed(run):
        repair = None
        if "planning_repair" in binding:
            first = binding["planning"]["action"]
            second = binding["planning_repair"]["action"]
            if first["idempotency_key"] == second["idempotency_key"]:
                raise ValueError("repair requires a distinct bound action")
            def repair(run_id):
                return propose(run_id, "planning_repair")
        state = compile_planner(propose, repair).invoke({
            "run_id": str(run), "agents": [a.model_dump(mode="json") for a in agents]})
        plan = Plan.model_validate({"tasks": [a["task"] for a in state["assignments"]]})
        checkpoint.install(run, plan, agents, capacity)

    def resolve(lease):
        assignment = lease.assignment
        entry = binding["actions"][assignment["actor"]][assignment["task"]["capability"]]
        action = {**entry["action"], "actor": assignment["actor"], "task_id": lease.task_id,
                  "run_id": str(run), "idempotency_key": lease.task_id}
        completion = None
        if entry.get("complete_product_task") is True:
            if run_lease is None or action.get("tool") != "quality.release":
                raise ValueError("bound product release requires a current run lease")
            def completion(task, action_id, receipt):
                control.complete_release(run_lease,task,action_id,receipt)
        key = assignment["task"]["key"]
        parents = [(parent,sender,receipt) for parent,sender,receipt in checkpoint.upstream_receipts(run,key)
                   if sender != assignment["actor"]]

        def handoff():
            for parent,sender,receipt in parents:
                bound = binding["handoffs"][key][parent]
                def invoke(phase, actor):
                    slot = bound[phase]
                    message = dict(slot["action"])
                    expected = {"tool":"message."+phase,"actor":actor,"task_id":lease.task_id,"run_id":str(run)}
                    if any(message.get(k)!=v for k,v in expected.items()):
                        raise ValueError("handoff action scope mismatch")
                    message["idempotency_key"] = str(uuid5(UUID(lease.task_id),parent+":"+phase))
                    return submit_model_action(address,headers(slot),message)
                message_id = str(UUID(invoke("send",sender)))
                ack = json.loads(invoke("ack",assignment["actor"]))
                expected = {"message_id":message_id,"sender":sender,"receiver":assignment["actor"],
                            "task_id":lease.task_id,"kind":"handoff","evidence_receipt":receipt}
                if not receipt or any(ack.get(k)!=v for k,v in expected.items()):
                    raise ValueError("handoff acknowledgement does not match completed prerequisite")
                if datetime.fromisoformat(ack["expires_at"]) <= datetime.now(timezone.utc):
                    raise ValueError("handoff expired")

        return BoundAction(address, headers(entry), action, completion, handoff if parents else None)

    while run_wave(checkpoint, run, resolve, capacity):
        pass
    return checkpoint.events(run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "cancel", "events", "resume-approval"))
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--binding", required=True, type=Path)
    parser.add_argument("--claim",action="store_true")
    parser.add_argument("--task-id", type=UUID)
    args = parser.parse_args()
    binding = json.loads(args.binding.read_text())
    checkpoint = Checkpoint(args.checkpoint)
    run = UUID(binding["run_id"])
    if args.command == "cancel":
        checkpoint.cancel(run)
    if args.command == "resume-approval":
        if args.task_id is None:
            parser.error("--task-id is required for resume-approval")
        checkpoint.resume_approval(run, args.task_id)
    if args.command in ("run", "resume-approval"):
        control = lease = None
        if args.claim:
            from worker.orchestrator.run_control import RunControl
            control = RunControl(os.environ["CONTROL_ADDRESS"],os.environ["NUSA_WORKER_GRANT"])
            lease = control.claim()
            if lease is None or lease.run != run:
                raise ValueError("no matching run lease")
        run_case(binding, checkpoint, os.environ["BROKER_ADDRESS"],control=control,run_lease=lease)
    print(json.dumps(checkpoint.events(run)))


if __name__ == "__main__":
    main()
