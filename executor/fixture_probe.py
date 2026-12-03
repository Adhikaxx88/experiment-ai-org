"""Prove the supported cases and conflict handling against real Git, Deep Agents and LiteLLM."""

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
from executor.worktrees import ParentConflict


def provider_calls():
    with urlopen("http://fake:8000/calls", timeout=5) as response:
        return json.load(response)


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
        bonus_id, conflict_id = UUID(int=5), UUID(int=6)
        bonus = PassingParent(bonus_id, f"subagent/{bonus_id}")
        conflicting = PassingParent(conflict_id, f"subagent/{conflict_id}")
        git(repository, "switch", "-c", bonus.branch, base)
        (repository / "bonus.py").write_text("BONUS = 2\n", encoding="utf-8")
        git(repository, "add", "bonus.py")
        git(repository, "commit", "-m", "Add parent bonus")
        bonus_sha = git(repository, "rev-parse", "HEAD")
        git(repository, "switch", "-c", conflicting.branch, base)
        calculator.write_text('"""Calculator fixture."""\nOFFSET = 7\n', encoding="utf-8")
        git(repository, "commit", "-am", "Set incompatible offset")
        conflict_sha = git(repository, "rev-parse", "HEAD")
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
            (4, "large", PassingParent(parent_id, parent_branch),
             "Use the inherited OFFSET and the BONUS from bonus.py.", None,
             '"""Calculator fixture."""\nOFFSET = 1\n',
             "from bonus import BONUS\n\ndef add(left, right):\n    return left + right + OFFSET + BONUS\n",
             "Implemented addition using both passing parents."),
        ):
            subtask = Subtask(
                id=UUID(int=number), run_id=UUID(int=10),
                goal="Implement an importable calculator.add.",
                done_when="Verify add(19, 23) for the requested offset.",
                tier=tier, context=(context,),
                depends_on=(parent_id, bonus_id) if tier == "large" else (
                    (parent_id,) if parent else ()
                ),
                rubric="PRIVATE_RUBRIC_CANARY",
            )
            checkout = fixture / f"checkout-{tier}"
            result = run_subtask(
                subtask, repository, checkout, base,
                base_url="http://proxy:4000/v1",
                parents=(bonus, parent) if tier == "large" else ((parent,) if parent else ()),
            )
            branch = f"subagent/{subtask.id}"
            assert git(checkout, "branch", "--show-current") == branch
            combined_base = git(checkout, "rev-parse", "HEAD^")
            if tier == "large":
                assert git(checkout, "rev-parse", "HEAD^1^2") == bonus_sha
                assert git(checkout, "rev-parse", "HEAD^1^1^2") == parent_sha
                assert git(checkout, "rev-parse", "HEAD^1^1^1") == base
                assert (checkout / "bonus.py").read_text(encoding="utf-8") == "BONUS = 2\n"
                assert not git(repository, "branch", "--list", "fixture-integration/*")
                assert "integrate-" not in git(repository, "worktree", "list", "--porcelain")
                assert not list(fixture.glob("integrate-*"))
            else:
                assert combined_base == expected_base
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
            assert value == {"small": "42", "medium": "43", "large": "45"}[tier]
            expected_messages.append({
                "goal": subtask.goal, "done_when": subtask.done_when, "context": [context],
            })
            print(f"{tier}: branch={branch} base={combined_base} commit={result.commit} "
                  f"value={value} summary={result.summary}")

        held = replace(subtask, id=UUID(int=7), depends_on=(parent_id, conflict_id))
        held_checkout = fixture / "held"
        worktrees = git(repository, "worktree", "list", "--porcelain")
        refs = git(repository, "for-each-ref", "--format=%(refname) %(objectname)")
        entries = sorted(fixture.iterdir())
        calls_before_conflict = provider_calls()
        try:
            run_subtask(
                held, repository, held_checkout, base, base_url="http://proxy:4000/v1",
                parents=(conflicting, PassingParent(parent_id, parent_branch)),
            )
        except ParentConflict as error:
            assert error.branch == conflicting.branch
            assert error.paths == ("calculator.py",)
            print(f"Held before checkout or dispatch: {error}")
        else:
            raise AssertionError("Expected the conflicting child to be held")
        assert not held_checkout.exists()
        assert provider_calls() == calls_before_conflict
        assert git(repository, "worktree", "list", "--porcelain") == worktrees
        assert git(repository, "for-each-ref", "--format=%(refname) %(objectname)") == refs
        assert sorted(fixture.iterdir()) == entries
        print("Conflict added zero provider calls and left no new refs, worktrees or paths.")

        assert git(repository, "rev-parse", "refs/heads/main") == main_sha
        assert git(repository, "rev-parse", parent_branch) == parent_sha
        assert not git(repository, "status", "--porcelain")
        assert git(repository, "rev-parse", bonus.branch) == bonus_sha
        assert git(repository, "rev-parse", conflicting.branch) == conflict_sha
        calls = provider_calls()
        assert [call["model"] for call in calls] == [
            "fixture-calculator-small", "fixture-calculator-medium", "fixture-calculator-large"
        ]
        for call, expected in zip(calls, expected_messages, strict=True):
            messages = call["messages"]
            assert [json.loads(msg["content"]) for msg in messages if msg["role"] == "user"] == [expected]
            assert canary not in json.dumps(messages)
            assert "PRIVATE_RUBRIC_CANARY" not in json.dumps(messages)
        print("Provider observed exactly one call per planned tier and only approved user context.")


if __name__ == "__main__":
    verify_calculator()
