"""Check Gateway against the pinned T02 strict proxy and fake provider."""

import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from time import monotonic, sleep
from urllib.request import urlopen
from uuid import uuid4

from budget_probe import provider_calls, proxy_request
from contracts import RunRecord

from .budget import BudgetExceeded, GatewayBudget


def wait_for(check, seconds):
    deadline = monotonic() + seconds
    while not check():
        if monotonic() >= deadline:
            raise AssertionError("Timed out waiting for fixture state")
        sleep(0.05)


def main():
    gateway = GatewayBudget("http://127.0.0.1:4000", os.environ["LITELLM_MASTER_KEY"])
    model = "budget-fixture"
    messages = [{"role": "user", "content": "local fixture"}]

    def new_key(cap):
        run = RunRecord(id=uuid4(), goal="Budget fixture")
        return gateway.create_run_key(run, [model], Decimal(cap))

    def complete(key, max_tokens=100):
        return gateway.complete(key, model, messages, max_tokens)

    def refuse(key):
        try:
            complete(key)
        except BudgetExceeded:
            return
        raise AssertionError("Expected Gateway to raise BudgetExceeded")

    before = len(provider_calls())
    refuse(new_key("0.02"))
    assert len(provider_calls()) == before
    print("gateway refusal: cap=0.02 requested_hold=0.05 provider_calls=0")

    key = new_key("0.05")
    with urlopen("http://fake:8000/pause", timeout=5):
        pass
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(complete, key)
        try:
            wait_for(lambda: len(provider_calls()) > before, seconds=8)
            refuse(key)
            assert not pending.done()
            assert len(provider_calls()) == before + 1
            print("gateway overlap: admitted=1 refused=1 provider_calls=1 while first pending")
        finally:
            with urlopen("http://fake:8000/release", timeout=5):
                pass
        assert pending.result()["usage"]["completion_tokens"] == 1

    expected = Decimal("0.0005")

    def settled():
        status, body = proxy_request("/key/info", key)
        assert status == 200, status
        assert body["info"]["max_budget"] == 0.05
        actual = Decimal(str(body["info"]["spend"]))
        return abs(actual - expected) <= Decimal("0.00000001")

    wait_for(settled, seconds=90)
    assert complete(key, max_tokens=99)["usage"]["completion_tokens"] == 1
    assert len(provider_calls()) == before + 2
    print("gateway settlement: spent=0.0005 followup_hold=0.0495 admitted provider_calls=2")


if __name__ == "__main__":
    main()
