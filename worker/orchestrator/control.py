"""Operator entry point for one approved case on a worker's private volume."""
import argparse
import json
import os
from pathlib import Path
from uuid import UUID

from worker.orchestrator.checkpoint import Checkpoint
from worker.orchestrator.dispatch import BoundAction, report_liveness, run_wave
from worker.orchestrator.planner import compile_planner, submit_model_action
from worker.orchestrator.task_plan import Agent, Plan


def run_case(binding: dict, checkpoint: Checkpoint, address: str):
    run = UUID(binding["run_id"])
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
        return BoundAction(address, headers(entry), action)

    while run_wave(checkpoint, run, resolve, capacity):
        pass
    return checkpoint.events(run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "cancel", "events", "resume-approval"))
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--binding", required=True, type=Path)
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
        run_case(binding, checkpoint, os.environ["BROKER_ADDRESS"])
    print(json.dumps(checkpoint.events(run)))


if __name__ == "__main__":
    main()
