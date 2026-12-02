import json
import os
import subprocess
import sys
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from deepagents import create_deep_agent
from fastapi import FastAPI
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from calculator_provider import SOURCE
from contracts import Attempt, RunRecord, Subtask, Tier


app = FastAPI()
CHECK = "import calculator.add and verify add(19, 23) == 42"


class CalculatorTask(BaseModel):
    goal: str
    left: Literal[19]
    right: Literal[23]


class Plan(BaseModel):
    goal: str
    done_when: str
    tier: Tier


def model_step(alias, prompt, run_id, subtask_id, tier, attempt):
    metadata = {
        "run_name": "t06-calculator", "session_id": str(run_id), "tags": ["fixture", alias],
        "subtask_id": str(subtask_id), "tier": tier, "attempt": attempt,
    }
    model = ChatOpenAI(
        model=alias,
        base_url="http://proxy:4000/v1",
        api_key=os.environ["LITELLM_MASTER_KEY"],
        include_response_headers=True,
        extra_body={"metadata": {"fixture_trace": metadata}},
        max_retries=0,
        timeout=15,
    )
    message = create_deep_agent(model=model).invoke({
        "messages": [{"role": "user", "content": prompt}],
    })["messages"][-1]
    headers = message.response_metadata["headers"]
    return message.content, {
        "call_id": headers["x-litellm-call-id"],
        "cost_usd": Decimal(headers["x-litellm-response-cost"]),
        "model": message.response_metadata["model_name"],
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/runs")
def submit(task: CalculatorTask):
    run_id, subtask_id, attempt_id = uuid4(), uuid4(), uuid4()
    with TemporaryDirectory(prefix="t06-calculator-") as scratch:
        worktree = Path(scratch)
        subprocess.run(["git", "init", "--quiet", scratch], check=True, timeout=5)
        plan_text, planning = model_step("planner", task.goal, run_id, subtask_id, "large", 1)
        plan = Plan.model_validate_json(plan_text)
        assert plan.done_when == CHECK
        subtask = Subtask(subtask_id, run_id, plan.goal, plan.done_when, plan.tier, status="succeeded")
        source, execution = model_step(plan.tier, plan.goal, run_id, subtask_id, plan.tier, 1)
        assert source == SOURCE, "Unexpected source from calculator fixture"
        (worktree / "calculator.py").write_text(source, encoding="utf-8")
        checked = subprocess.check_output([
            sys.executable, "-B", "-c",
            "import sys; from calculator import add; print(add(*map(int, sys.argv[1:])))",
            str(task.left), str(task.right),
        ], cwd=worktree, text=True, timeout=5)
        result = int(checked)
        assert result == 42
        attempt = Attempt(attempt_id, subtask.id, 1, plan.tier, "succeeded",
                          execution["model"], execution["cost_usd"])
        run = RunRecord(run_id, task.goal, (subtask,), (attempt,), "succeeded")
        return {
            "run": asdict(run),
            "output": {"function": "calculator.add", "operands": [task.left, task.right], "result": result},
            "cost_usd": {"planning": planning["cost_usd"], "execution": execution["cost_usd"],
                         "total": planning["cost_usd"] + execution["cost_usd"]},
            "trace": {"session_id": str(run.id), "planning_call_id": planning["call_id"],
                      "execution_call_id": execution["call_id"]},
        }
