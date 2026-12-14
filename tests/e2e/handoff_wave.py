"""Exercise two scheduler processes against the disposable, signed Broker fixture."""
import json
import sys
from pathlib import Path
from uuid import UUID

from worker.orchestrator.checkpoint import Checkpoint
from worker.orchestrator.control import run_case
from worker.orchestrator.dispatch import BoundAction, run_wave
from worker.orchestrator.task_plan import Agent, Plan


def main(data):
    binding = data["binding"]
    run = UUID(binding["run_id"])
    db = Checkpoint(Path(data["checkpoint"]))
    if data["phase"] == "parent":
        agents = tuple(Agent.model_validate(v) for v in binding["agents"])
        plan = Plan.model_validate({"tasks":[{"key":"purchase","objective":"Publish verified quote",
            "done_when":["release receipt"],"capability":"release"},{"key":"dependent",
            "objective":"Prepare dependent quote","done_when":["quote receipt"],
            "capability":"quote","depends_on":["purchase"]}]})
        db.install(run,plan,agents,1)
        entry = binding["actions"]["buyer"]["release"]
        import os
        headers = {**entry["versions"],"Nusa-Grant":entry["grant"],
                   "Authorization":"Bearer "+os.environ[entry["assertion_env"]]}
        from worker.orchestrator.run_control import RunControl, RunLease
        control = RunControl(data["control"],os.environ["NUSA_WORKER_GRANT"])
        claimed = RunLease(run,data["generation"],{})
        def complete(task, action, receipt):
            control.complete_release(claimed,task,action,receipt)
        def resolve(lease):
            assert lease.assignment["task"]["key"] == "purchase"
            return BoundAction(data["address"],headers,entry["action"],complete)
        assert run_wave(db,run,resolve,1) == 1
        assert db.events(run)[-1][2] == "SUCCEEDED"
    else:
        events = run_case(binding,db,data["address"])
        assert sum(state=="SUCCEEDED" for _,_,state in events) == 2


if __name__ == "__main__":
    main(json.load(sys.stdin))
