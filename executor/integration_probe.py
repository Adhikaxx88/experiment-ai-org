"""Verify T14 Executor against pinned T10-a planning and Gateway snapshots."""

from dataclasses import asdict, replace
from decimal import Decimal
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from contracts import RunRecord
from gateway.transport import RunTransport
from orchestrator.fixture import CALCULATOR, FakePlanner, plan

from executor.integration import FixtureChecks, execute_fixture
from executor.quality_probe import GATEWAY, command, provider_calls, run_python
from executor.runner import PassingParent
from executor.test_worktrees import git


MODELS = ["small", "medium", "large", "evaluator-medium"]
OPERATIONS = "from calculator import add, subtract, multiply, divide; assert (add(6,2), subtract(6,2), multiply(6,2), divide(6,2)) == (8,4,12,3)"
ZERO = (
    "from calculator import divide\ntry:\n    divide(1, 0)\n"
    "except ZeroDivisionError:\n    pass\nelse:\n    raise AssertionError('expected ZeroDivisionError')"
)


def checks(done, regression="pass", *, tests=False):
    def checked(path, source):
        result = run_python(path, source)
        return result.stderr if result.returncode else None

    def build_lint(path):
        return checked(path, (
            "from pathlib import Path\nfor path in Path('.').glob('*.py'):\n"
            "    data = path.read_bytes()\n    compile(data, str(path), 'exec')\n"
            "    assert bytes([9]) not in data"
        ))

    def done_when(path):
        if tests:
            result = command(path, [sys.executable, "-B", "-m", "unittest", "test_calculator"])
            if result.returncode:
                return result.stderr
            assert "Ran 2 tests" in result.stderr
            return None
        return checked(path, done)

    return FixtureChecks(build_lint, done_when, lambda path: checked(path, regression))


def configured_repo(root):
    repo = root / "repo"
    repo.mkdir()
    hooks = root / "hooks"
    hooks.mkdir()
    git(repo, "init", "-b", "main")
    for name, value in (
        ("user.name", "Fixture"), ("user.email", "fixture@example.invalid"),
        ("commit.gpgsign", "false"), ("core.hooksPath", str(hooks)),
    ):
        git(repo, "config", name, value)
    (repo / "private.txt").write_text("PRIVATE_T14_CANARY", encoding="utf-8")
    git(repo, "add", "private.txt")
    git(repo, "commit", "-m", "Fixture base")
    return repo, git(repo, "rev-parse", "HEAD")


def settle(db, transport, receipt):
    deadline = monotonic() + 80
    while monotonic() < deadline:
        cost = transport.settled_cost(db, receipt)
        if cost is not None:
            assert cost == Decimal("0.0005"), cost
            return cost
        sleep(0.5)
    raise AssertionError("Native settlement did not arrive")


def verify(root, db):
    repo, base = configured_repo(root)
    run_id = uuid4()
    tasks = plan(run_id, CALCULATOR, FakePlanner()).subtasks
    record = RunRecord(run_id, CALCULATOR.goal, tasks)
    transport = RunTransport(GATEWAY, record, MODELS, Decimal("2.00"))
    parent = ()
    expected_base = base
    before = len(provider_calls())
    results = []
    for name, subtask, expected_tier, file, task_checks in (
        ("A", tasks[0], "small", "calculator.py", checks(OPERATIONS)),
        ("B", tasks[1], "small", "calculator.py", checks(ZERO, OPERATIONS)),
        ("C", tasks[2], "medium", "test_calculator.py", checks("", OPERATIONS + "\n" + ZERO, tests=True)),
    ):
        checkout = root / name
        result = execute_fixture(
            subtask, repo, checkout, base, transport=transport,
            allowed_files=(file,), checks=task_checks, parents=parent,
        )
        artifact = result.artifact
        assert artifact is not None and artifact.changed_files == (file,)
        assert artifact.summary == subtask.goal and artifact.patch.startswith("diff --git")
        assert artifact.base == expected_base
        assert result.quality.status == "passed", result.quality
        assert result.quality.checks == ("patch_scope", "build_lint", "done_when", "regression")
        assert git(checkout, "rev-parse", "HEAD^") == expected_base
        assert git(checkout, "rev-parse", "HEAD") == artifact.commit
        assert git(checkout, "branch", "--show-current") == f"subagent/{subtask.id}"
        assert git(repo, "rev-parse", "refs/heads/main") == base
        assert not git(checkout, "status", "--porcelain")
        call, = result.calls
        assert call.tier == expected_tier and call.subtask_id == subtask.id
        assert call.status == "completed" and call.role == "execution"
        assert call.attempt_no == 1 and call.receipt.routed_model == f"openai/fixture-calculator-{expected_tier}"
        assert (call.receipt.input_tokens, call.receipt.output_tokens, call.receipt.total_tokens) == (1, 1, 2)
        assert str(call.attempt_id) != call.receipt.native_request_id
        results.append((name, result))
        parent = (PassingParent(subtask.id, artifact.branch),)
        expected_base = artifact.commit

    ref_snapshot = git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
    try:
        execute_fixture(tasks[1], repo, root / "missing-parent", base,
                        transport=transport, allowed_files=("calculator.py",), checks=checks(ZERO))
    except ValueError as error:
        assert "passing parents" in str(error).lower()
    else:
        raise AssertionError("Missing parent was admitted")
    try:
        execute_fixture(tasks[0], repo, root / "invalid-scope", base,
                        transport=transport, allowed_files=("private.txt",), checks=checks(OPERATIONS))
    except ValueError as error:
        assert "Writable paths" in str(error)
    else:
        raise AssertionError("Unapproved file was admitted")
    assert not (root / "missing-parent").exists() and not (root / "invalid-scope").exists()
    assert git(repo, "for-each-ref", "--format=%(refname) %(objectname)") == ref_snapshot
    assert len(provider_calls()) - before == 3
    for (name, result), observed, task in zip(results, provider_calls()[before:], tasks, strict=True):
        call, = result.calls
        payload = json.loads(observed["messages"][-1]["content"])
        assert payload["attempt_id"] == str(call.attempt_id) and payload["run_id"] == str(run_id)
        assert tuple(payload["context"]) == task.context and "PRIVATE_T14_CANARY" not in str(payload)
        assert not {"key", "api_key", "authorization"} & payload.keys()
        cost = settle(db, transport, call.receipt)
        print(f"{name}: tier={call.tier} base={result.artifact.base} commit={result.artifact.commit} "
              f"file={result.artifact.changed_files[0]} attempt={call.attempt_id} "
              f"native={call.receipt.native_request_id} cost={cost}")

    for name, cap, rubric, expected, count in (
        ("rubric", "2.00", "Review the calculator operations", "passed", 2),
        ("execution-refusal", "0.02", None, "stopped_budget", 0),
        ("evaluation-refusal", "0.0502", "Review the calculator operations", "stopped_budget", 1),
    ):
        run = RunRecord(uuid4(), name)
        task = replace(tasks[0], run_id=run.id, id=uuid4(), rubric=rubric)
        bound = RunTransport(GATEWAY, run, MODELS, Decimal(cap))
        previous_calls = len(provider_calls())

        def settled_transport(alias, messages, max_tokens):
            content, receipt = bound(alias, messages, max_tokens)
            if name == "evaluation-refusal":
                settle(db, bound, receipt)
            return content, receipt

        result = execute_fixture(
            task, repo, root / name, base, transport=settled_transport,
            allowed_files=("calculator.py",), checks=checks(OPERATIONS),
        )
        assert result.quality.status == expected and not result.quality.failures
        assert len(provider_calls()) - previous_calls == count
        assert all(call.attempt_no == 1 for call in result.calls)
        assert (result.artifact is not None) == (count > 0)
        if count:
            assert result.artifact.commit == git(root / name, "rev-parse", "HEAD")
        if rubric:
            execution, evaluation = result.calls
            assert (execution.role, evaluation.role, evaluation.tier) == ("execution", "evaluator", "medium")
            assert execution.attempt_id == evaluation.attempt_id and evaluation.evaluator_attempt == 1
        if expected == "stopped_budget":
            assert result.calls[-1].status == "budget_refused" and result.calls[-1].receipt is None
        else:
            assert result.quality.evaluations[0].cost_usd is None
            assert evaluation.receipt.routed_model == "openai/fixture-grader-medium"
            assert evaluation.receipt.native_request_id != execution.receipt.native_request_id
            assert settle(db, bound, execution.receipt) + settle(db, bound, evaluation.receipt) == Decimal("0.001")
        print(f"{name}: {expected}, provider_calls={count}, artifact={result.artifact is not None}, "
              f"roles={[call.role for call in result.calls]}")

    for name, goal in (("invalid-output", "Invalid fixture output"), ("missing-output", "Missing fixture output")):
        run = RunRecord(uuid4(), name)
        task = replace(tasks[0], run_id=run.id, id=uuid4(), goal=goal, tier="large")
        result = execute_fixture(
            task, repo, root / name, base,
            transport=RunTransport(GATEWAY, run, MODELS, Decimal("2.00")),
            allowed_files=("calculator.py",), checks=checks(OPERATIONS),
        )
        assert result.quality.status == "new_task" and result.artifact is None
        assert len(result.quality.failures) == len(result.calls) == 2
        assert all(call.status == "invalid_response" and call.receipt for call in result.calls)
        assert git(root / name, "rev-parse", "HEAD") == base
        assert not (root / name / "unexpected.py").exists()
        print(f"{name}: exhausted large with two bad responses, no artifact or out-of-scope write")

    assert git(repo, "rev-parse", "refs/heads/main") == base
    assert all(git(repo, "rev-parse", item.artifact.branch) == item.artifact.commit for _, item in results)
    assert not list(root.glob("t14-check-*"))
    assert "t14-check-" not in git(repo, "worktree", "list", "--porcelain")
    sample = asdict(results[0][1])
    assert set(sample) == {"quality", "artifact", "calls"}
    assert set(sample["calls"][0]["receipt"]) == {
        "native_request_id", "input_tokens", "output_tokens", "total_tokens", "routed_model",
    }
    print("Preserved main and parent refs; removed validation worktrees; result schema contains no key.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="integration-fixture-", dir=Path(__file__).resolve().parent) as scratch:
        with psycopg.connect("postgresql://fixture:fixture@postgres:5432/fixture", autocommit=True) as db:
            verify(Path(scratch), db)
