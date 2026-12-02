"""Single-attempt Executor runner for the local calculator fixture."""

import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from contracts import Subtask
from deepagents import create_deep_agent
from deepagents.backends import StateBackend
from langchain_openai import ChatOpenAI

from executor.worktrees import _git, commit_worktree, create_worktree


@dataclass(frozen=True, slots=True)
class PassingParent:
    subtask_id: UUID
    branch: str


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    commit: str
    summary: str


def run_subtask(
    subtask: Subtask,
    repository: Path,
    checkout: Path,
    run_base: str,
    *,
    base_url: str,
    parent: PassingParent | None = None,
) -> ExecutionResult:
    """Run the calculator fixture with the context and tier from the plan."""
    passed_ids = () if parent is None else (parent.subtask_id,)
    if len(subtask.depends_on) > 1:
        raise ValueError("The base for multiple passing parents is undecided")
    if subtask.depends_on != passed_ids:
        raise ValueError("The passing parent must match the planned dependency")

    create_worktree(
        repository, checkout, subtask.id, run_base,
        parent_branch=None if parent is None else parent.branch,
    )
    model = ChatOpenAI(
        model=subtask.tier,
        base_url=base_url,
        api_key="sk-local-t12-fixture",
        max_retries=0,
        timeout=15,
    )
    agent = create_deep_agent(
        model=model,
        backend=StateBackend(),
        system_prompt=(
            "For the calculator fixture, return a JSON object with two string fields: "
            "source (Python code to append to calculator.py) and summary."
        ),
    )
    prompt = json.dumps({
        "goal": subtask.goal,
        "done_when": subtask.done_when,
        "context": subtask.context,
    })
    message = agent.invoke({"messages": [{"role": "user", "content": prompt}]})[
        "messages"
    ][-1]
    if not isinstance(message.content, str):
        raise ValueError("Expected a text response from the fixture model")
    response = json.loads(message.content)
    if not isinstance(response, dict):
        raise ValueError("Expected a JSON object from the fixture model")
    source, summary = response.get("source"), response.get("summary")
    if not all(isinstance(value, str) and value.strip() for value in (source, summary)):
        raise ValueError("The fixture response requires source and summary text")

    calculator = checkout / "calculator.py"
    if calculator.is_symlink() or not calculator.is_file():
        raise ValueError("The calculator fixture requires a regular calculator.py")
    with calculator.open("a", encoding="utf-8") as file:
        file.write(source)
    _git(checkout, "add", "--", "calculator.py")
    commit = commit_worktree(checkout, subtask.id, summary)
    return ExecutionResult(commit=commit, summary=summary)
