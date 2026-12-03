"""Verify the shared run transport against the native proxy and fixture trace receiver."""

import os
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import psycopg
from contracts import Attempt, RunRecord, Subtask
from langsmith import Client

from .budget import BudgetExceeded, GatewayBudget
from .cost_trace import TraceContext, create_ledger, record_attempt
from .cost_trace_probe import ACTUAL, MODEL, PROXY, USAGE, provider, request_json, wait_until
from .transport import RunTransport


CAP = Decimal("0.095")
ROUTED_MODEL = "openai/gpt-4o-mini"


def paid_calls(db):
    return db.execute(
        """SELECT request_id, spend, prompt_tokens, completion_tokens, total_tokens
           FROM "LiteLLM_SpendLogs" WHERE spend > 0 ORDER BY request_id"""
    ).fetchall()


def main():
    gateway = GatewayBudget(PROXY, os.environ["LITELLM_MASTER_KEY"])
    run = RunRecord(uuid4(), "T14 shared transport fixture")
    transport = RunTransport(gateway, run, [MODEL], CAP)
    session = uuid4()
    tags = ["t14", "fake-provider"]
    client = Client(
        api_url="http://127.0.0.1:8000", api_key="local-trace-fixture",
        auto_batch_tracing=False, omit_traced_runtime_info=True,
    )

    expected_attempts = {}
    expected_spend = {}
    expected_spans = {}
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        create_ledger(db)
        for role, tier in (("planning", "small"), ("execution", "medium"), ("evaluation", "large")):
            subtask = Subtask(uuid4(), run.id, role, "One response", tier)
            start = datetime.now(UTC)
            content, receipt = transport(MODEL, [{"role": "user", "content": role}], 70)
            end = datetime.now(UTC)
            assert content == "fake provider reached"
            assert receipt.routed_model == ROUTED_MODEL, receipt.routed_model
            assert (receipt.input_tokens, receipt.output_tokens, receipt.total_tokens) == (1, 60, 61)
            assert receipt.native_request_id not in expected_spend
            cost = wait_until(lambda: transport.settled_cost(db, receipt), lambda value: value is not None, 75)
            assert isinstance(cost, Decimal) and cost == ACTUAL
            attempt = Attempt(uuid4(), subtask.id, 1, tier, "succeeded", receipt.routed_model, cost)
            assert str(attempt.id) != receipt.native_request_id
            record_attempt(
                db, client, run, attempt, Decimal("0"), USAGE,
                TraceContext(session, tags, start, end), receipt=receipt,
            )
            expected_spend[receipt.native_request_id] = (cost, 1, 60, 61)
            expected_attempts[attempt.id] = (receipt.native_request_id, subtask.id, tier, 1, ROUTED_MODEL, cost, 1, 60, 61)
            expected_spans[str(attempt.id)] = {
                "run_name": run.goal, "run_id": str(run.id), "subtask_id": str(subtask.id),
                "tier": tier, "attempt": 1, "cost_usd": str(cost),
                "native_request_id": receipt.native_request_id,
            }
            print(f"role={role} native_request={receipt.native_request_id} attempt={attempt.id} model={receipt.routed_model} usage=1/60/61 cost={cost}")

        try:
            transport(MODEL, [{"role": "user", "content": "over cap"}], 20)
        except BudgetExceeded:
            pass
        else:
            raise AssertionError("Request over the shared run cap was admitted")

        calls = provider("count")
        assert [call["max_tokens"] for call in calls] == [70, 70, 70]
        assert db.execute('SELECT count(*), count(DISTINCT api_key) FROM "LiteLLM_SpendLogs" WHERE spend > 0').fetchone() == (3, 1)
        assert {request_id: (Decimal(str(cost)), *usage) for request_id, cost, *usage in paid_calls(db)} == expected_spend
        assert db.execute("SELECT id, opening_spend FROM gateway_t09.runs").fetchall() == [(run.id, Decimal("0"))]
        rows = db.execute("""
            SELECT id, native_request_id, subtask_id, tier, attempt_no, routed_model,
                   cost_usd, input_tokens, output_tokens, total_tokens
            FROM gateway_t09.attempts WHERE run_id = %s
        """, (run.id,)).fetchall()
        assert len(rows) == 3 and {row[0]: row[1:] for row in rows} == expected_attempts
        total = db.execute("""
            SELECT r.opening_spend + SUM(a.cost_usd)
            FROM gateway_t09.runs r JOIN gateway_t09.attempts a ON a.run_id = r.id
            WHERE r.id = %s GROUP BY r.id
        """, (run.id,)).fetchone()[0]
        assert total == Decimal("0.09")

    spans = request_json("http://127.0.0.1:8000/captured")
    assert len(spans) == 3 and {span["id"] for span in spans} == expected_spans.keys()
    for span in spans:
        assert span["name"] == run.goal and span["session_id"] == str(session)
        assert span["tags"] == tags and span["inputs"]["model"] == ROUTED_MODEL
        assert span["outputs"]["usage_metadata"] == USAGE
        metadata = span["extra"]["metadata"]
        expected = expected_spans[span["id"]]
        assert {name: metadata[name] for name in expected} == expected
    print(f"shared run: run_rows=1 paid_keys=1 native_paid=3 ledger_attempts=3 spans=3 total={total} cap={CAP}")
    print(f"refusal: BudgetExceeded http=422 fake_calls={len(calls)} paid_records_added=0")


if __name__ == "__main__":
    main()
