"""Offline model double with the production planner, checkpoint and protected dispatch."""
import json
import os
import sqlite3
from contextlib import closing
import sys
from pathlib import Path
from uuid import UUID

from worker.orchestrator.checkpoint import Checkpoint
from worker.orchestrator.dispatch import BoundAction, run_wave
from worker.orchestrator.planner import compile_planner
from worker.orchestrator.task_plan import Agent, Plan


def main(data):
    action = data["action"]
    run, task = UUID(action["run_id"]), UUID(action["task_id"])
    checkpoint = Checkpoint(Path(data["checkpoint"]))
    agent = Agent(actor=action["actor"],capabilities=["orders"],model_alias="small")
    if data["phase"] == "plan":
        # This model double returns a decomposition of the actual submitted case.
        # Only the protected Broker can execute the resulting simulated purchase.
        output = {"tasks":[dict(key="purchase",objective=data["goal"],done_when=data["criteria"],
                                capability="orders",depends_on=[])]}
        state = compile_planner(lambda _:json.dumps(output)).invoke(
            dict(run_id=str(run),agents=[agent.model_dump(mode="json")]))
        assignment, = state["assignments"]
        assert assignment["actor"] == agent.actor and UUID(assignment["task_id"]) == task
        checkpoint.install(run,Plan(tasks=[assignment["task"]]),(agent,),1)
    elif data["phase"] == "resume":
        checkpoint.resume_approval(run,task)
    else:
        raise ValueError("unexpected phase")
    bound = BoundAction(data["address"],data["headers"],action)
    assert run_wave(checkpoint,run,lambda lease:bound,1)==1
    assert checkpoint.events(run)[-1][2] == ("WAITING_APPROVAL" if data["phase"]=="plan" else "SUCCEEDED")

    folder = os.environ.get("NUSA_T24_BACKUP_INPUT")
    if folder and data["phase"] == "resume":
        with closing(sqlite3.connect(checkpoint.path)) as source, closing(
                sqlite3.connect(Path(folder)/"scheduler.sqlite")) as backup:
            source.backup(backup)


if __name__ == "__main__":
    main(json.load(sys.stdin))
