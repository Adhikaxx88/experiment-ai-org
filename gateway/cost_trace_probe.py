"""Verify one synthetic Gateway charge from strict hold to recorded span."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from time import monotonic, sleep
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from contracts import Attempt, RunRecord, Subtask
from langsmith import Client

from .budget import BudgetExceeded, GatewayBudget
from .cost_trace import TraceContext, create_ledger, record_attempt


PROXY = "http://proxy:4000"
MODEL = "budget-fixture"
OPENING = Decimal("0.40")
CAP = Decimal("2.00")
ACTUAL = Decimal("0.03")
USAGE = {"input_tokens": 1, "output_tokens": 60, "total_tokens": 61}


def request_json(url, key=None, payload=None):
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    request = Request(url, data=json.dumps(payload).encode() if payload is not None else None, headers=headers)
    with urlopen(request, timeout=8) as response:
        return json.load(response)


def wait_until(read, matches, timeout):
    deadline = monotonic() + timeout
    while True:
        value = read()
        if matches(value):
            return value
        if monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for fixture state: {value!r}")
        sleep(0.25)


def provider(action):
    return request_json(f"http://fake:8000/{action}")


def key_spend(key):
    info = request_json(f"{PROXY}/key/info", key)["info"]
    assert Decimal(str(info["max_budget"])) == CAP
    # LiteLLM stores this balance as floating point.
    return Decimal(str(info["spend"])).quantize(Decimal("0.00000001"))


def complete_with_hold(gateway, key):
    messages = [{"role": "user", "content": "synthetic charge fixture"}]
    provider("pause")
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(gateway.complete, key, MODEL, messages, 100)
        try:
            wait_until(lambda: provider("count"), lambda calls: len(calls) == 1, 8)
            # USD 1.60 fits the opening balance only without the outstanding USD 0.05.
            try:
                gateway.complete(key, MODEL, messages, 3200)
            except BudgetExceeded:
                pass
            else:
                raise AssertionError("Request competing with the hold was admitted")
            assert not first.done()
            assert provider("count") == [{"path": "/v1/chat/completions", "max_tokens": 100}]
            print("hold: opening=0.40 cap=2.00 held=0.05 competing_hold=1.60 http=422 fake_calls=1 first_pending=true")
        finally:
            provider("release")
        result = first.result()
    assert result["usage"]["prompt_tokens"] == 1
    assert result["usage"]["completion_tokens"] == 60
    assert result["usage"]["total_tokens"] == 61
    return result["id"]


def check_trace(expected_id, expected_session, tags, run, subtask, attempt):
    spans = request_json("http://127.0.0.1:8000/captured")
    assert len(spans) == 1
    span = spans[0]
    assert span["id"] == str(expected_id) and span["run_type"] == "llm"
    assert span["name"] == run.goal and span["session_id"] == str(expected_session)
    assert span["tags"] == tags
    metadata = span["extra"]["metadata"]
    expected = {
        "run_name": run.goal, "run_id": str(run.id), "subtask_id": str(subtask.id),
        "tier": attempt.tier, "attempt": attempt.attempt_no, "cost_usd": str(ACTUAL),
    }
    assert {field: metadata[field] for field in expected} == expected
    assert span["outputs"]["usage_metadata"] == USAGE
    print(f"trace: endpoint=/runs spans=1 attempt_id={expected_id} session_id={expected_session} tags={tags}")
    print(f"trace: metadata={expected} usage={USAGE}")


def main():
    master = os.environ["LITELLM_MASTER_KEY"]
    gateway = GatewayBudget(PROXY, master)
    run = RunRecord(uuid4(), "T09-a synthetic cost trace")
    subtask = Subtask(uuid4(), run.id, "Fixture subtask", "One completion", "medium")
    key = request_json(f"{PROXY}/key/generate", master, {
        "models": [MODEL], "max_budget": float(CAP), "spend": float(OPENING),
        "metadata": {"run_id": str(run.id)},
    })["key"]
    assert key_spend(key) == OPENING
    assert provider("count") == []
    start = datetime.now(UTC)
    request_id = complete_with_hold(gateway, key)
    end = datetime.now(UTC)
    settled = wait_until(lambda: key_spend(key), lambda spend: spend == Decimal("0.43"), 75)

    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=True) as db:
        rows = wait_until(
            lambda: db.execute(
                """SELECT request_id, spend, prompt_tokens, completion_tokens, total_tokens
                   FROM "LiteLLM_SpendLogs" WHERE api_key = %s AND spend > 0""",
                (sha256(key.encode()).hexdigest(),),
            ).fetchall(),
            bool, 75,
        )
        assert len(rows) == 1
        logged_id, native_charge, input_tokens, output_tokens, total_tokens = rows[0]
        assert logged_id == request_id
        cost = Decimal(str(native_charge))
        usage = {"input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": total_tokens}
        assert cost == ACTUAL and usage == USAGE and OPENING + cost == settled

        attempt = Attempt(uuid4(), subtask.id, 1, subtask.tier, "succeeded", MODEL, cost)
        session = uuid4()
        tags = ["t09-a", "fake-provider"]
        client = Client(
            api_url="http://127.0.0.1:8000", api_key="local-trace-fixture",
            auto_batch_tracing=False, omit_traced_runtime_info=True,
        )
        create_ledger(db)
        record_attempt(db, client, run, attempt, OPENING, usage, TraceContext(session, tags, start, end))

    with psycopg.connect(dsn) as db:
        row = db.execute(
            """SELECT a.id, a.subtask_id, a.tier, a.attempt_no, a.cost_usd,
                      a.input_tokens, a.output_tokens, a.total_tokens,
                      r.opening_spend + SUM(a.cost_usd) OVER (PARTITION BY r.id)
               FROM gateway_t09.runs r JOIN gateway_t09.attempts a ON a.run_id = r.id WHERE r.id = %s""",
            (run.id,),
        ).fetchall()
        assert row == [(attempt.id, subtask.id, "medium", 1, ACTUAL, 1, 60, 61, settled)]
    print(f"settled: native_request={request_id} actual={ACTUAL} litellm_spend={settled:.2f} postgres_total={row[0][-1]:.2f} fake_calls={len(provider('count'))}")
    check_trace(attempt.id, session, tags, run, subtask, attempt)


if __name__ == "__main__":
    main()
