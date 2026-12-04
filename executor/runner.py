"""Single-attempt Executor runner for the local calculator fixture."""

import json
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from contracts import Subtask
from deepagents import create_deep_agent
from deepagents.backends import StateBackend
from langchain_openai import ChatOpenAI

from executor.worktrees import _git, combine_parents, commit_worktree, create_worktree


@dataclass(frozen=True, slots=True)
class PassingParent:
    subtask_id: UUID
    branch: str


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    commit: str
    summary: str


def prepare_checkout(
    subtask: Subtask, repository: Path, checkout: Path, run_base: str,
    parents: tuple[PassingParent, ...],
) -> None:
    by_id = {parent.subtask_id: parent.branch for parent in parents}
    dependencies = subtask.depends_on
    if len(by_id) != len(parents) or len(set(dependencies)) != len(dependencies):
        raise ValueError("Duplicate passing parent or planned dependency")
    if by_id.keys() != set(dependencies):
        raise ValueError("Passing parents must match the planned dependencies")

    branches = tuple(by_id[dependency] for dependency in dependencies)
    parent_branch = branches[0] if len(branches) == 1 else None
    if len(branches) > 1:
        run_base = combine_parents(repository, run_base, branches, checkout.parent)
    create_worktree(repository, checkout, subtask.id, run_base, parent_branch=parent_branch)


def run_subtask(
    subtask: Subtask,
    repository: Path,
    checkout: Path,
    run_base: str,
    *,
    base_url: str,
    parents: tuple[PassingParent, ...] = (),
) -> ExecutionResult:
    """Run the calculator fixture with the context and tier from the plan."""
    prepare_checkout(subtask, repository, checkout, run_base, parents)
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
