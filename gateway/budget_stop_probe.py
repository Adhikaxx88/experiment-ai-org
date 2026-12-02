"""Verify the budget stop policy against the isolated T02 fixture."""

import asyncio
import os
from decimal import Decimal
from urllib.request import urlopen
from uuid import uuid4

from budget_probe import provider_calls, proxy_request
from contracts import Attempt, RunRecord, Subtask

from .budget import BudgetExceeded, GatewayBudget
from .budget_probe import wait_for
from .budget_stop import RunBudgetStop


MODEL = "budget-fixture"
MESSAGES = [{"role": "user", "content": "local budget stop fixture"}]


def key_spend(key, cap):
    status, body = proxy_request("/key/info", key)
    assert status == 200, status
    assert Decimal(str(body["info"]["max_budget"])) == Decimal(cap)
    return Decimal(str(body["info"]["spend"]))


async def check_stop(gateway, master):
    run = RunRecord(id=uuid4(), goal="Strict budget stop")
    # The fixture seeds historical spend without issuing model calls.
    status, created = proxy_request("/key/generate", master, {
        "models": [MODEL], "max_budget": 2, "spend": 1.95,
        "metadata": {"run_id": str(run.id)},
    })
    assert status == 200, status
    key = created["key"]
    assert key_spend(key, "2") == Decimal("1.95")

    policy = RunBudgetStop()
    audit = []
    attempts = []
    finished = Subtask(uuid4(), run.id, "finished", "done", "small")
    finished_attempt = Attempt(uuid4(), finished.id, 1, finished.tier, "succeeded")

    async def finish():
        attempts.append(finished_attempt)
        return finished_attempt

    done = policy.start(finish)
    assert await done is finished_attempt

    cancellable_started = asyncio.Event()
    cancellable_finalized = asyncio.Event()

    async def sibling():
        cancellable_started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancellable_finalized.set()

    async def dispatch(name):
        audit.append((name, "small", 1))
        return await asyncio.to_thread(gateway.complete, key, MODEL, MESSAGES, 100)

    async def check_blocked():
        audit.append(("unexpected", "medium", 2))
        return await dispatch("unexpected")

    before = len(provider_calls())
    with urlopen("http://fake:8000/pause", timeout=5):
        pass
    try:
        sibling_task = policy.start(sibling)
        await asyncio.wait_for(cancellable_started.wait(), 5)
        first = policy.start(lambda: dispatch("first"))
        await asyncio.to_thread(wait_for, lambda: len(provider_calls()) > before, 8)
        assert not first.done()
        refused = policy.start(lambda: dispatch("refused"))
        try:
            await refused
        except BudgetExceeded:
            pass
        else:
            raise AssertionError("Overlapping hold was admitted")
        results = await asyncio.gather(first, sibling_task, return_exceptions=True)
        assert all(isinstance(value, asyncio.CancelledError) for value in results)
        assert cancellable_finalized.is_set()
        try:
            policy.start(check_blocked)
        except BudgetExceeded:
            pass
        else:
            raise AssertionError("Budget stop allowed a new dispatch")
        assert done.result() is finished_attempt
        assert attempts == [finished_attempt]
        assert audit == [("first", "small", 1), ("refused", "small", 1)]
        assert provider_calls()[before:] == [{"path": "/v1/chat/completions", "max_tokens": 100}]
        print("stop: spent=1.95 cap=2.00 holds=0.05+0.05 provider_calls=1 refused=1")
        print("stop: cancelled_active=2 finished_preserved=1 new_dispatch=0 failed_attempts=0 retries=0 escalations=0")
    finally:
        with urlopen("http://fake:8000/release", timeout=5):
            pass

    await asyncio.to_thread(
        wait_for, lambda: key_spend(key, "2") == Decimal("1.9505"), 90,
    )
    print("stop settlement: spent=1.9505 actual_cost=0.0005 after cancellation")


def check_proxy_cap(gateway, master):
    cap = Decimal("0.00025")
    run = RunRecord(id=uuid4(), goal="Distinct run with available key budget")
    key = gateway.create_run_key(run, [MODEL], Decimal("2"))
    assert key_spend(key, "2") == 0

    def global_spend():
        status, body = proxy_request("/global/spend", master)
        assert status == 200, status
        assert Decimal(str(body["max_budget"])) == cap
        return Decimal(str(body["spend"] or 0))

    wait_for(lambda: global_spend() >= Decimal("0.0005"), 90)
    spent = global_spend()
    before = len(provider_calls())
    try:
        gateway.complete(key, MODEL, MESSAGES, 100)
    except BudgetExceeded:
        pass
    else:
        raise AssertionError("Proxy-wide budget admitted a new run")
    assert len(provider_calls()) == before and key_spend(key, "2") == 0
    print(f"proxy: spend={spent:.4f} cap={cap} other_run_spend=0 provider_calls=0")


if __name__ == "__main__":
    master = os.environ["LITELLM_MASTER_KEY"]
    gateway = GatewayBudget("http://127.0.0.1:4000", master)
    asyncio.run(check_stop(gateway, master))
    check_proxy_cap(gateway, master)
