"""Reviewer-only connected T14 probe. Source component files remain unmodified."""
import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from http.server import ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import psycopg
from contracts import Attempt, RunRecord
from executor.fixture_probe import provider_calls
from executor.quality import BudgetStop, Candidate, QualityChecks, run_quality
from executor.quality_probe import verify_case
from gateway.budget import BudgetExceeded, GatewayBudget
from gateway.cost_trace import TraceContext, create_ledger, record_attempt
from gateway.cost_trace_fakes import TraceReceiver
from gateway.cost_trace_probe import request_json, wait_until
from langsmith import Client
from orchestrator.fixture import CALCULATOR, FakePlanner, plan
from orchestrator.scheduler import Completion, Job, Scheduler


def scheduled_calculator():
    run_id = uuid4()
    fake = FakePlanner()
    planned = plan(run_id, CALCULATOR, fake)
    assert fake.calls == [(CALCULATOR.goal, "large")]
    a, b, c = planned.subtasks
    assert (a.tier, b.tier, c.tier) == ("small", "small", "medium")
    assert b.depends_on == (a.id,) and c.depends_on == (b.id,)
    scheduler = Scheduler(run_id, tuple(Job(task, task.context) for task in planned.subtasks))
    scheduler.step()
    assert scheduler.active == (a.id,)
    return planned, scheduler


def passing_boundary():
    planned, scheduler = scheduled_calculator()
    a, b, _ = planned.subtasks
    run = RunRecord(a.run_id, "T14 connected calculator", planned.subtasks)
    proxy = "http://proxy:4000"
    gateway = GatewayBudget(proxy, "sk-local-t12-fixture")
    key = gateway.create_run_key(run, ["small", "medium"], Decimal("2"))
    info = request_json(f"{proxy}/key/info", key)["info"]
    assert info["metadata"]["run_id"] == str(run.id)
    baseline = len(provider_calls())
    calls = []
    stages = []
    expected_source = "def add(left, right):\n    return left + right\n"

    def propose(tier, number, feedback):
        assert (tier, number, feedback) == (a.tier, 1, None)
        payload = {"fixture": "calculator-t13", "purpose": "execute", "fault": None,
                   "goal": a.goal, "context": a.context}
        response = gateway.complete(key, tier, [{"role": "user", "content": json.dumps(payload)}], 100)
        calls.append(response)
        result = json.loads(response["choices"][0]["message"]["content"])
        return Candidate(result["source"], result["summary"])

    def check(stage, verify):
        def wrapped(candidate):
            stages.append(stage)
            return None if verify(candidate) else f"{stage} failed"
        return wrapped

    def done_when(candidate):
        # The fake response is checked byte-for-byte before evaluating controlled source.
        assert candidate.patch == expected_source
        functions = {}
        exec(compile(candidate.patch, "<known fake>", "exec"), functions)
        return functions["add"](19, 23) == 42

    def unexpected_evaluation(*args):
        raise AssertionError("Planner provided no rubric")

    checks = QualityChecks(
        check("patch_scope", lambda candidate: candidate.patch == expected_source),
        check("build_lint", lambda candidate: compile(candidate.patch, "<known fake>", "exec") is not None),
        check("done_when", done_when),
        check("regression", lambda candidate: candidate.summary == "Implemented calculator addition."),
    )
    started = datetime.now(UTC)
    quality = run_quality(a.tier, a.rubric, propose, checks, unexpected_evaluation)
    assert quality.status == "passed" and tuple(stages) == quality.checks
    paid, = calls
    observed, = provider_calls()[baseline:]
    assert observed["model"] == "fixture-calculator-small"
    assert json.loads(observed["messages"][-1]["content"])["goal"] == a.goal

    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=True) as db:
        native, = wait_until(
            lambda: db.execute(
                'SELECT request_id,spend,prompt_tokens,completion_tokens,total_tokens FROM "LiteLLM_SpendLogs" WHERE api_key=%s AND spend>0',
                (sha256(key.encode()).hexdigest(),),
            ).fetchall(), bool, 75,
        )
        request_id, charge, prompt, completion, total = native
        cost = Decimal(str(charge))
        assert request_id == paid["id"] and cost == Decimal("0.0005")
        usage = {"input_tokens": prompt, "output_tokens": completion, "total_tokens": total}
        assert usage == {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
        settled = wait_until(lambda: Decimal(str(request_json(f"{proxy}/key/info", key)["info"]["spend"])),
                             lambda spend: spend == cost, 75)
        attempt = Attempt(uuid4(), a.id, 1, a.tier, "succeeded", observed["model"], cost)
        tags = ["t14-fixture"]
        with ThreadingHTTPServer(("127.0.0.1", 0), TraceReceiver) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}"
                client = Client(api_url=endpoint, api_key="local-t14-placeholder",
                                auto_batch_tracing=False, omit_traced_runtime_info=True)
                create_ledger(db)
                record_attempt(db, client, run, attempt, Decimal(0), usage,
                               TraceContext(run.id, tags, started, datetime.now(UTC)))
                span, = request_json(f"{endpoint}/captured")
                assert span["id"] == str(attempt.id) and span["session_id"] == str(run.id)
                assert span["tags"] == tags and span["outputs"]["usage_metadata"] == usage
                assert span["extra"]["metadata"] == {
                    "run_name": run.goal, "run_id": str(run.id), "subtask_id": str(a.id),
                    "tier": a.tier, "attempt": 1, "cost_usd": str(cost),
                }
            finally:
                server.shutdown()
                thread.join()
    with psycopg.connect(dsn) as db:
        persisted, = db.execute(
            "SELECT a.id,a.subtask_id,r.opening_spend+a.cost_usd FROM gateway_t09.attempts a "
            "JOIN gateway_t09.runs r ON r.id=a.run_id WHERE r.id=%s", (run.id,),
        ).fetchall()
        assert persisted == (attempt.id, a.id, settled)
    scheduler.step(Completion(a.id, passed=quality.status == "passed"))
    assert scheduler.active == (b.id,)
    print(json.dumps({"case": "connected-a", "run": str(run.id), "a": str(a.id), "b": str(b.id),
                      "tier": a.tier, "native_request": request_id, "attempt": str(attempt.id),
                      "quality": quality.status, "ledger_usd": str(settled), "trace_count": 1,
                      "scheduler_events": [entry.event for entry in scheduler.trace]}))


def evaluator_stop_boundary():
    planned, scheduler = scheduled_calculator()
    a = planned.subtasks[0]
    proxy = "http://proxy:4000"
    master = "sk-local-t12-fixture"
    gateway = GatewayBudget(proxy, master)
    key = request_json(f"{proxy}/key/generate", master, {
        "models": ["evaluator-medium"], "max_budget": 2, "spend": 1.98,
        "metadata": {"run_id": str(a.run_id)},
    })["key"]
    before = len(provider_calls())
    attempts = []
    admission = []
    candidate = Candidate("def add(left, right):\n    return left + right\n", "Prechecked fixture patch")

    def propose(tier, number, feedback):
        attempts.append((tier, number, feedback))
        return candidate

    def evaluate(patch, rubric, tier, attempt, number):
        admission.append((attempt, number))
        try:
            gateway.complete(key, "evaluator-medium", [{"role": "user", "content": rubric}], 100)
        except BudgetExceeded as error:
            raise BudgetStop from error
        raise AssertionError("Over-cap evaluation was admitted")

    ok = lambda patch: None
    result = run_quality(a.tier, "Local calculator acceptance", propose, QualityChecks(ok, ok, ok, ok), evaluate)
    assert result.status == "stopped_budget" and result.candidate is candidate
    assert not result.failures and not result.evaluations
    assert attempts == [("small", 1, None)] and admission == [(1, 1)]
    assert len(provider_calls()) == before
    info = request_json(f"{proxy}/key/info", key)["info"]
    assert Decimal(str(info["spend"])) == Decimal("1.98") and Decimal(str(info["max_budget"])) == Decimal("2")
    assert scheduler.active == (a.id,)
    print(json.dumps({"case": "connected-evaluator-stop", "opening": "1.98", "hold": "0.05",
                      "cap": "2.00", "dispatch": 0, "failed_attempts": 0, "retry": 0,
                      "patch_preserved": True, "scheduler_state": "no budget-stop report interface"}))


if __name__ == "__main__":
    passing_boundary()
    evaluator_stop_boundary()
    verify_case("t14-pinned-retry", verdicts=("needs_revision", "failed", "satisfied"))
    verify_case("t14-pinned-evaluator-budget", budget=True)
