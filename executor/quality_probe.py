"""Run the full T13-a quality-loop acceptance against local LiteLLM and Git."""

import json
import subprocess
import sys
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from uuid import uuid4

from contracts import RunRecord, Subtask
from gateway.budget import BudgetExceeded, GatewayBudget

from executor.fixture_probe import provider_calls
from executor.quality import BudgetStop, Candidate, Evaluation, QualityChecks, run_quality
from executor.test_worktrees import git
from executor.worktrees import commit_worktree, create_worktree


ROOT = Path(__file__).resolve().parent
PROXY = "http://proxy:4000"
MASTER = "sk-local-t12-fixture"
CAP = Decimal("2.00")
RATE = Decimal("0.0005")
MAX_TOKENS = 100
MARKER = "calculator-t13"
STAGES = ("patch_scope", "build_lint", "done_when", "regression")
REGRESSION = "from calculator import subtract; assert subtract(19, 23) == -4"
DONE_WHEN = "from calculator import add; assert add(19, 23) == 42"
BASE_SOURCE = "def subtract(left, right):\n    return left - right\n"
GATEWAY = GatewayBudget(PROXY, MASTER)


def command(checkout, args, data=None):
    return subprocess.run(
        args, cwd=checkout, input=data, capture_output=True, text=True, timeout=10,
    )


def run_python(checkout, source):
    return command(checkout, [sys.executable, "-B", "-c", source])


def failure(output):
    return output.stderr.strip().splitlines()[-1] if output.stderr.strip() else "nonzero exit"


def apply_candidate(candidate, checked, base):
    git(checked, "reset", "--hard", base)
    verification = command(checked, ["git", "apply", "--check", "-"], candidate.patch)
    if verification.returncode:
        return failure(verification)
    stats = command(checked, ["git", "apply", "--numstat", "-z", "-"], candidate.patch)
    stats.check_returncode()
    names = [line.split("\t", 2)[-1] for line in stats.stdout.split("\x00") if line]
    if names != ["calculator.py"]:
        return f"out-of-scope files: {names}"
    command(checked, ["git", "apply", "-"], candidate.patch).check_returncode()
    return None


def build_lint(checked):
    built = run_python(
        checked, "from pathlib import Path; compile(Path('calculator.py').read_bytes(), 'calculator.py', 'exec')",
    )
    if built.returncode:
        return failure(built)
    if "\t" in (checked / "calculator.py").read_text(encoding="utf-8"):
        return "fixture lint rejects tabs"
    return None


def seed_budget(models, run_id, spend, cap):
    request = Request(
        f"{PROXY}/key/generate",
        data=json.dumps({
            "models": models, "max_budget": float(cap), "spend": float(spend),
            "metadata": {"run_id": str(run_id)},
        }).encode(),
        headers={"Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)["key"]


def assert_seeded_budget(key, spend):
    request = Request(f"{PROXY}/key/info", headers={"Authorization": f"Bearer {key}"})
    with urlopen(request, timeout=10) as response:
        info = json.load(response)["info"]
    assert Decimal(str(info["spend"])) == spend
    assert Decimal(str(info["max_budget"])) == CAP


def verify_case(name, *, fault=None, verdicts=(), budget=False):
    rubric = "Add must satisfy the calculator rubric." if verdicts or budget else None
    record = RunRecord(uuid4(), f"T13-a calculator {name}")
    subtask = Subtask(uuid4(), record.id, "Implement calculator.add", DONE_WHEN, "small",
                      context=("calculator.py",), rubric=rubric)
    starting_spend = Decimal("1.98") if budget else Decimal("0.00")
    models = ["small", "medium", "large", "evaluator-medium"]
    if budget:
        key = seed_budget(models, record.id, starting_spend, CAP)
        assert_seeded_budget(key, starting_spend)
    else:
        key = GATEWAY.create_run_key(record, models, CAP)
    calls_before = len(provider_calls())
    decisions, dispatches, traces = [], [], []
    pending = iter(verdicts)

    def complete(alias, purpose, tier, attempt, **payload):
        tags = [MARKER, purpose, tier]
        trace = {
            "run_name": name, "session_id": str(record.id), "tags": tags,
            "subtask_id": str(subtask.id), "tier": tier, "attempt": attempt,
        }
        dispatches.append(alias)
        response = GATEWAY.complete(key, alias, [{
            "role": "user",
            "content": json.dumps({"fixture": MARKER, "purpose": purpose, "trace": trace, **payload}),
        }], MAX_TOKENS)
        expected_family = "grader" if purpose == "evaluate" else "calculator"
        expected_model = f"fixture-{expected_family}-{tier}"
        assert response["model"] in (alias, expected_model), response["model"]
        cost = RATE * response["usage"]["completion_tokens"]
        assert cost == Decimal("0.0005"), response["usage"]
        traces.append({**trace, "call_id": response["id"], "model": expected_model, "response_model": response["model"], "cost_usd": cost})
        return json.loads(response["choices"][0]["message"]["content"]), traces[-1]

    with TemporaryDirectory(prefix="quality-fixture-", dir=ROOT) as scratch:
        root = Path(scratch)
        repo = root / "repo"
        repo.mkdir()
        hooks = root / "no-hooks"
        hooks.mkdir()
        git(repo, "init", "-b", "main")
        for option, value in (
            ("user.name", "Fixture"), ("user.email", "fixture@example.invalid"),
            ("commit.gpgsign", "false"), ("core.hooksPath", str(hooks)),
        ):
            git(repo, "config", option, value)
        (repo / "calculator.py").write_text(BASE_SOURCE, encoding="utf-8")
        git(repo, "add", "calculator.py")
        git(repo, "commit", "-m", "Calculator baseline")
        base = git(repo, "rev-parse", "HEAD")
        assert run_python(repo, REGRESSION).returncode == 0
        checkout = root / "proposal"
        create_worktree(repo, checkout, subtask.id, base)
        checked = root / "quality"
        git(repo, "worktree", "add", "--detach", str(checked), base)
        attempts = []
        kept_commit = None

        def propose(tier, attempt, feedback):
            nonlocal kept_commit
            attempts.append((tier, attempt, feedback))
            if budget:
                # The historical spend includes the candidate already produced.
                output = {"source": "def add(left, right):\n    return left + right\n",
                          "summary": "Retained calculator patch"}
            else:
                output, _ = complete(tier, "execute", tier, attempt, fault=fault,
                                     feedback=feedback, goal=subtask.goal, context=subtask.context)
            calculator = checkout / "calculator.py"
            baseline = BASE_SOURCE.replace("left - right", "right - left") if fault == "regression" else BASE_SOURCE
            calculator.write_text(baseline + output["source"] + f"\n# Attempt {attempt}\n", encoding="utf-8")
            if fault == "scope":
                (checkout / "unplanned.py").write_text("# outside scope\n", encoding="utf-8")
                git(checkout, "add", "unplanned.py")
            git(checkout, "add", "calculator.py")
            kept_commit = commit_worktree(checkout, subtask.id, output["summary"])
            patch = git(checkout, "diff", "--binary", base, kept_commit) + "\n"
            if fault == "patch":
                patch = "invalid patch\n"
            return Candidate(patch, output["summary"])

        def evaluate(candidate, rubric, tier, attempt, evaluator_attempt):
            try:
                reply, trace = complete("evaluator-medium", "evaluate", "medium", attempt,
                                        evaluator_attempt=evaluator_attempt,
                                        execution_tier=tier, patch=candidate.patch,
                                        summary=candidate.summary,
                                        rubric=rubric, fixture_verdict=next(pending, None))
            except BudgetExceeded as error:
                raise BudgetStop from error
            return Evaluation(reply["verdict"], trace["cost_usd"], trace["call_id"])

        def audit(stage, check):
            def run(candidate):
                decisions.append(stage)
                return check(candidate)
            return run

        def check_python(source):
            result = run_python(checked, source)
            return failure(result) if result.returncode else None

        checks = QualityChecks(
            audit("patch_scope", lambda candidate: apply_candidate(candidate, checked, base)),
            audit("build_lint", lambda candidate: build_lint(checked)),
            audit("done_when", lambda candidate: check_python(subtask.done_when)),
            audit("regression", lambda candidate: check_python(REGRESSION)),
        )
        result = run_quality(subtask.tier, subtask.rubric, propose, checks, evaluate)
        calls = provider_calls()[calls_before:]
        assert git(repo, "rev-parse", "refs/heads/main") == base
        assert git(checkout, "rev-parse", "HEAD") == kept_commit
        assert git(checkout, "diff", "--binary", base, kept_commit)
        assert not git(checkout, "status", "--porcelain")
        if fault:
            stop = {"patch": 1, "scope": 1, "build": 2, "lint": 2, "done_when": 3, "regression": 4}[fault]
            assert decisions == list(STAGES[:stop]) * 6
            assert result.status == "new_task" and len(result.failures) == 6
            assert [tier for tier, _, _ in attempts] == ["small", "small", "medium", "medium", "large", "large"]
            assert [feedback for _, _, feedback in attempts] == [None, *result.failures[:-1]]
            assert result.failures[0].startswith(STAGES[stop - 1] + ":")
            assert not result.evaluations and len(calls) == len(dispatches) == 6
        elif budget:
            assert RATE * MAX_TOKENS == Decimal("0.05")
            assert dispatches == ["evaluator-medium"] and not calls and not traces
            assert_seeded_budget(key, starting_spend)
            assert result.status == "stopped_budget" and not result.failures and not result.evaluations
            assert attempts == [("small", 1, None)]
            assert decisions == list(STAGES)
        elif verdicts == ("grader_error", "grader_error"):
            assert result.status == "held_for_review" and not result.failures
            assert attempts == [("small", 1, None)]
            assert [entry.verdict for entry in result.evaluations] == list(verdicts)
            assert dispatches == ["small", "evaluator-medium", "evaluator-medium"]
        else:
            assert result.status == "passed" and result.checks == STAGES
            assert [entry.verdict for entry in result.evaluations] == list(verdicts)
            assert result.failures == tuple(verdict for verdict in verdicts if verdict in ("failed", "needs_revision"))
            assert len(attempts) == 1 + len(result.failures)
            assert [feedback for _, _, feedback in attempts] == [None, *result.failures]
            assert dispatches.count("evaluator-medium") == len(verdicts)

        if not budget:
            assert len({trace["call_id"] for trace in traces}) == len(traces)
            assert [call["model"] for call in calls] == [trace["model"] for trace in traces]
            for call, trace in zip(calls, traces, strict=True):
                observed = json.loads(call["messages"][-1]["content"])
                assert observed["trace"] == {field: trace[field] for field in observed["trace"]}
                if observed["purpose"] == "evaluate":
                    assert observed["patch"] and observed["rubric"] == rubric
                    assert observed["summary"]
            if result.status == "held_for_review":
                assert json.loads(calls[-1]["messages"][-1]["content"])["patch"] == result.candidate.patch
                assert json.loads(calls[-2]["messages"][-1]["content"])["patch"] == result.candidate.patch
        if budget or result.status == "held_for_review":
            assert (checkout / "calculator.py").read_text(encoding="utf-8").startswith(BASE_SOURCE + "def add")
            assert git(checkout, "diff", "--binary", base, kept_commit) + "\n" == result.candidate.patch
        print(json.dumps({
            "case": name, "status": result.status, "tier": result.tier, "commit": kept_commit,
            "summary": result.candidate.summary, "files": git(checkout, "diff", "--name-only", base, kept_commit).splitlines(),
            "checks": decisions, "attempts": attempts, "failures": result.failures,
            "evaluations": [asdict(evaluation) for evaluation in result.evaluations],
            "provider_calls": len(calls), "traces": traces,
            "synthetic_cost_usd": sum((trace["cost_usd"] for trace in traces), Decimal(0)),
            **({"starting_spend": starting_spend, "cap": CAP, "evaluator_hold": RATE * MAX_TOKENS} if budget else {}),
        }, default=str))


if __name__ == "__main__":
    verify_case("no-rubric")
    verify_case("rubric-satisfied", verdicts=("satisfied",))
    verify_case("rubric-revision-and-failed", verdicts=("needs_revision", "failed", "satisfied"))
    verify_case("grader-error-hold", verdicts=("grader_error", "grader_error"))
    verify_case("budget-refusal", budget=True)
    for fault in ("patch", "scope", "build", "lint", "done_when", "regression"):
        verify_case(f"short-circuit-{fault}", fault=fault, verdicts=("satisfied",))
