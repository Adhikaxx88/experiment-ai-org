"""Prove the two supported cases against real Git, Deep Agents and LiteLLM."""

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from uuid import UUID

from contracts import Subtask
from executor.runner import PassingParent, run_subtask
from executor.test_worktrees import git


def verify_calculator():
    root = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="calculator-fixture-", dir=root) as scratch:
        fixture = Path(scratch)
        repository = fixture / "repo"
        repository.mkdir()
        git(repository, "init", "-b", "main")
        hooks = fixture / "empty-hooks"
        hooks.mkdir()
        git(repository, "config", "core.hooksPath", str(hooks))
        git(repository, "config", "commit.gpgsign", "false")
        git(repository, "config", "user.name", "Fixture")
        git(repository, "config", "user.email", "fixture@example.invalid")
        calculator = repository / "calculator.py"
        calculator.write_text('"""Calculator fixture."""\n', encoding="utf-8")
        canary = "PRIVATE_REPOSITORY_CONTEXT_CANARY"
        (repository / "private.txt").write_text(canary, encoding="utf-8")
        git(repository, "add", ".")
        git(repository, "commit", "-m", "Base")
        base = git(repository, "rev-parse", "HEAD")

        parent_id = UUID(int=1)
        parent_branch = f"subagent/{parent_id}"
        git(repository, "switch", "-c", parent_branch)
        calculator.write_text('"""Calculator fixture."""\nOFFSET = 1\n', encoding="utf-8")
        git(repository, "commit", "-am", "Set parent offset")
        parent_sha = git(repository, "rev-parse", "HEAD")
        git(repository, "switch", "main")
        git(repository, "commit", "--allow-empty", "-m", "Advance main")
        main_sha = git(repository, "rev-parse", "HEAD")

        expected_messages = []
        for number, tier, parent, context, expected_base, prior_source, source, summary in (
            (2, "small", None, "Add inputs without an offset.", base,
             '"""Calculator fixture."""\n', "def add(left, right):\n    return left + right\n",
             "Implemented calculator addition."),
            (3, "medium", PassingParent(parent_id, parent_branch),
             "Use the inherited OFFSET constant.", parent_sha,
             '"""Calculator fixture."""\nOFFSET = 1\n',
             "def add(left, right):\n    return left + right + OFFSET\n",
             "Implemented addition using the parent offset."),
        ):
            subtask = Subtask(
                id=UUID(int=number), run_id=UUID(int=10),
                goal="Implement an importable calculator.add.",
                done_when="Verify add(19, 23) for the requested offset.",
                tier=tier, context=(context,),
                depends_on=(parent_id,) if parent else (),
                rubric="PRIVATE_RUBRIC_CANARY",
            )
            checkout = fixture / f"checkout-{tier}"
            result = run_subtask(
                subtask, repository, checkout, base,
                base_url="http://proxy:4000/v1", parent=parent,
            )
            branch = f"subagent/{subtask.id}"
            assert git(checkout, "branch", "--show-current") == branch
            assert git(checkout, "rev-parse", "HEAD^") == expected_base
            assert git(repository, "rev-parse", branch) == result.commit
            assert git(checkout, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD") == "calculator.py"
            assert (checkout / "calculator.py").read_text(encoding="utf-8") == prior_source + source
            assert not git(checkout, "status", "--porcelain")
            assert result.summary == summary
            assert git(checkout, "log", "-1", "--format=%s") == summary
            value = subprocess.check_output(
                [sys.executable, "-B", "-c", "from calculator import add; print(add(19, 23))"],
                cwd=checkout, text=True, timeout=5,
            ).strip()
            assert value == ("43" if parent else "42")
            expected_messages.append({
                "goal": subtask.goal, "done_when": subtask.done_when, "context": [context],
            })
            print(f"{tier}: branch={branch} base={expected_base} commit={result.commit} "
                  f"value={value} summary={result.summary}")

        held = replace(subtask, id=UUID(int=4), depends_on=(parent_id, UUID(int=5)))
        held_checkout = fixture / "held"
        try:
            run_subtask(
                held, repository, held_checkout, base, base_url="http://proxy:4000/v1",
                parent=PassingParent(parent_id, parent_branch),
            )
        except ValueError as error:
            assert str(error) == "The base for multiple passing parents is undecided"
        else:
            raise AssertionError("Expected the multi-parent subtask to be held")
        assert not held_checkout.exists()
        assert not git(repository, "branch", "--list", f"subagent/{held.id}")
        print("Multi-parent subtask held before creating a checkout or calling the provider.")

        assert git(repository, "rev-parse", "refs/heads/main") == main_sha
        assert git(repository, "rev-parse", parent_branch) == parent_sha
        assert not git(repository, "status", "--porcelain")
        with urlopen("http://fake:8000/calls", timeout=5) as response:
            calls = json.load(response)
        assert [call["model"] for call in calls] == [
            "fixture-calculator-small", "fixture-calculator-medium"
        ]
        for call, expected in zip(calls, expected_messages, strict=True):
            messages = call["messages"]
            assert [json.loads(msg["content"]) for msg in messages if msg["role"] == "user"] == [expected]
            assert canary not in json.dumps(messages)
            assert "PRIVATE_RUBRIC_CANARY" not in json.dumps(messages)
        print("Provider observed exactly one call per planned tier and only approved user context.")


if __name__ == "__main__":
    verify_calculator()
