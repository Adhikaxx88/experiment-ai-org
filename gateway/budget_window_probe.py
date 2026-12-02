"""Exercise role sharing and the proxy's native timed budget reset."""

import os
import sys
from datetime import UTC, datetime
from decimal import Decimal
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from budget_probe import provider_calls, proxy_request
from contracts import RunRecord
from litellm.constants import LITELLM_PROXY_BUDGET_NAME

from .budget import BudgetExceeded, GatewayBudget


MODEL = "budget-fixture"
PROXY = "http://127.0.0.1:4000"
ACTUAL = Decimal("0.0005")
GLOBAL_CAP = Decimal("0.00075")
WINDOW_DURATION = "120s"
WINDOW_WAIT_TIMEOUT = 130
# The proxy flushes every 30 to 35 seconds. Allow for a skipped flush.
SETTLEMENT_TIMEOUT = 75
MIN_WINDOW_HEADROOM = SETTLEMENT_TIMEOUT + 10


def eventually(read, matches, seconds, description):
    deadline = monotonic() + seconds
    while True:
        value = read()
        if matches(value):
            return value
        if monotonic() >= deadline:
            raise AssertionError(f"{description}: timed out, last checkpoint={value}")
        sleep(0.5)


def key_info(key):
    status, payload = proxy_request("/key/info", key)
    assert status == 200, status
    return payload["info"]


def key_spend(key):
    return Decimal(str(key_info(key)["spend"]))


def call(gateway, key, role, max_tokens):
    response = gateway.complete(key, MODEL, [{"role": "user", "content": role}], max_tokens)
    assert response["usage"]["completion_tokens"] == 1
    return response["id"]


def refuse(gateway, key, role, max_tokens):
    try:
        call(gateway, key, role, max_tokens)
    except BudgetExceeded:
        return
    raise AssertionError(f"{role} was admitted over budget")


def check_roles(gateway):
    run = RunRecord(id=uuid4(), goal="Shared role budget")
    cap = Decimal("0.0025")
    key = gateway.create_run_key(run, [MODEL], cap)
    info = key_info(key)
    assert info["metadata"]["run_id"] == str(run.id)
    assert Decimal(str(info["max_budget"])) == cap and key_spend(key) == 0
    results = set()
    for stage, (role, tokens) in enumerate(
        (("planner", 1), ("executor", 2), ("evaluator", 3)), start=1,
    ):
        results.add(call(gateway, key, role, tokens))
        expected = ACTUAL * stage
        spent = eventually(lambda: key_spend(key), lambda value: value == expected, 50, role)
        print(f"role={role} utc={datetime.now(UTC).isoformat()} http=200 hold={ACTUAL * tokens} spend={spent} cap={cap} fake_calls={len(provider_calls())}")

    refuse(gateway, key, "evaluator-repeat", 3)
    assert len(results) == 3
    assert [entry["max_tokens"] for entry in provider_calls()] == [1, 2, 3]
    assert key_spend(key) == ACTUAL * 3
    print(f"role=evaluator-repeat utc={datetime.now(UTC).isoformat()} http=422 spend=0.0015 cap=0.0025 fake_calls=3 keys_used=1")


def proxy_checkpoint(connection):
    row = connection.execute(
        """SELECT clock_timestamp(), spend, max_budget, budget_duration, budget_reset_at
           FROM "LiteLLM_UserTable" WHERE user_id = %s""",
        (LITELLM_PROXY_BUDGET_NAME,),
    ).fetchone()
    if row is None:
        return None
    now, spend, cap, duration, reset_at = row
    if reset_at is not None and reset_at.tzinfo is None:
        reset_at = reset_at.replace(tzinfo=UTC)
    return now, Decimal(str(spend)), Decimal(str(cap)), duration, reset_at


def checkpoint(connection, label, http):
    state = proxy_checkpoint(connection)
    now, spend, cap, duration, reset_at = state
    assert cap == GLOBAL_CAP and duration == WINDOW_DURATION
    print(
        f"{label} utc={now.isoformat()} reset_at={reset_at.isoformat()} "
        f"spend={spend} cap={cap} duration={duration} http={http} fake_calls={len(provider_calls())}"
    )
    return state


def window_seconds_left(state):
    now, _, _, _, reset_at = state
    return (reset_at - now).total_seconds()


def check_window(gateway):
    keys = [
        gateway.create_run_key(RunRecord(id=uuid4(), goal=role), [MODEL], Decimal("2"))
        for role in ("window-run-a", "window-run-b")
    ]
    assert len(set(keys)) == 2
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as connection:
        read = lambda: proxy_checkpoint(connection)
        eventually(read, lambda row: row is not None and row[4] is not None, 10, "proxy budget row")
        if "--near-boundary" in sys.argv[2:]:
            eventually(
                read, lambda row: 0 < window_seconds_left(row) <= 40,
                WINDOW_WAIT_TIMEOUT, "startup in the last 40 seconds of a native window",
            )
            checkpoint(connection, "near-boundary-start", "-")
        observed = checkpoint(connection, "window-observed", "-")
        assert observed[1] == 0
        if window_seconds_left(observed) < MIN_WINDOW_HEADROOM:
            # Wait for the scheduler to advance the actual DB window before dispatch.
            checkpoint(connection, "window-waiting-for-reset", "-")
            eventually(
                read,
                lambda row: row[4] > observed[4] and row[1] == 0
                and window_seconds_left(row) >= MIN_WINDOW_HEADROOM,
                WINDOW_WAIT_TIMEOUT, "fresh native window with settlement headroom",
            )
        now, spend, _, _, boundary = checkpoint(connection, "window-start", "-")
        assert spend == 0 and len(provider_calls()) == 0
        assert (boundary - now).total_seconds() > SETTLEMENT_TIMEOUT

        first_id = call(gateway, keys[0], "window-run-a", 1)
        checkpoint(connection, "window-run-a", 200)
        second_id = call(gateway, keys[1], "window-run-b", 1)
        checkpoint(connection, "window-run-b", 200)
        assert first_id != second_id and len(provider_calls()) == 2
        eventually(read, lambda row: row[1] == ACTUAL * 2, SETTLEMENT_TIMEOUT, "aggregate from two run keys")
        now, _, _, _, reset_at = checkpoint(connection, "window-aggregate", "-")
        assert now < reset_at == boundary and [key_spend(key) for key in keys] == [ACTUAL, ACTUAL]

        refuse(gateway, keys[0], "window-over-cap", 1)
        now, _, _, _, reset_at = checkpoint(connection, "window-refusal", 422)
        assert now < reset_at == boundary and len(provider_calls()) == 2

        eventually(read, lambda row: row[4] > boundary and row[1] == 0, WINDOW_WAIT_TIMEOUT, "native scheduled reset")
        now, _, _, _, reset_at = checkpoint(connection, "next-window-reset", "-")
        assert boundary <= now < reset_at
        assert (reset_at - now).total_seconds() > SETTLEMENT_TIMEOUT
        next_boundary = reset_at
        assert [key_spend(key) for key in keys] == [ACTUAL, ACTUAL]

        third_id = call(gateway, keys[0], "next-window-run-a", 1)
        checkpoint(connection, "next-window-admitted", 200)
        assert third_id not in {first_id, second_id} and len(provider_calls()) == 3
        eventually(read, lambda row: row[1] == ACTUAL, SETTLEMENT_TIMEOUT, "next-window settlement")
        now, _, _, _, reset_at = checkpoint(connection, "next-window-settled", "-")
        assert now < reset_at == next_boundary
        assert [key_spend(key) for key in keys] == [ACTUAL * 2, ACTUAL]


if __name__ == "__main__":
    gateway = GatewayBudget(PROXY, os.environ["LITELLM_MASTER_KEY"])
    {"roles": check_roles, "window": check_window}[sys.argv[1]](gateway)
