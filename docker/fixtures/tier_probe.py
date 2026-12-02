import json
import os
from collections import Counter
from decimal import Decimal
from pathlib import Path
from time import monotonic, sleep

import yaml

from budget_probe import provider_calls, proxy_request
from tier_trace import TRACE


FIXTURES = Path(__file__).parent
EXPECTED = {"small": 7, "medium": 4, "large": 5}


def tier(price):
    if price < Decimal("0.40"):
        return "small"
    if price <= Decimal("1.20"):
        return "medium"
    return "large"


def audit():
    catalog = json.loads((FIXTURES / "tier-catalog.json").read_text())
    deployments = yaml.safe_load((FIXTURES / "tier-config.yaml").read_text())["model_list"]
    assert Counter(row["tier"] for row in catalog) == EXPECTED
    assert Counter(row["model_name"] for row in deployments) == EXPECTED
    assert len({row["name"] for row in catalog}) == 16
    assert len({row["litellm_params"]["model"] for row in deployments}) == 16
    for row, deployment in zip(catalog, deployments, strict=True):
        slug = "".join(c.lower() if c.isalnum() else " " for c in row["name"])
        assert deployment["litellm_params"]["model"] == "openai/fixture-" + "-".join(slug.split())
        assert deployment["model_name"] == row["tier"] == tier(Decimal(row["deck"]))
        assert deployment["litellm_params"]["api_base"] == "http://fake:8000/v1"
        if row["cache"] is None and "unverified" in row["basis"]:
            print(f"{row['name']}: missing cache rate")
            continue
        input_rate, output_rate = Decimal(row["input"]), Decimal(row["output"])
        cache = Decimal(row["cache"]) if row["cache"] is not None else input_rate
        blended = (7 * cache + 2 * input_rate + output_rate) / 10
        print(f"{row['name']}: deck={row['deck']} published={blended} tier={tier(blended)} "
              f"price_match={blended == Decimal(row['deck'])} tier_match={tier(blended) == row['tier']}")
    return deployments


def probe(deployments):
    key = os.environ["LITELLM_MASTER_KEY"]
    status, models = proxy_request("/v1/models", key)
    assert status == 200 and {item["id"] for item in models["data"]} == EXPECTED.keys()
    TRACE.unlink(missing_ok=True)
    first_call_count = len(provider_calls())
    for alias in EXPECTED:
        metadata = {
            "run_name": "t05-fixture", "session_id": "fixture-session", "tags": ["fixture", alias],
            "subtask_id": f"fixture-{alias}", "tier": alias, "attempt": 1,
        }
        status, body = proxy_request("/v1/chat/completions", key, {
            "model": alias, "messages": [{"role": "user", "content": "Local fixture"}],
            "max_tokens": 8, "metadata": {"fixture_trace": metadata},
        })
        assert status == 200, (status, body)
        response = body["choices"][0]["message"]["content"]
        assert response == "fake provider reached", body
        print(f"{alias}: HTTP {status}, {response}")
    deadline = monotonic() + 10
    records = []
    while len(records) < 3 and monotonic() < deadline:
        if TRACE.exists():
            records = [json.loads(line) for line in TRACE.read_text().splitlines()]
        sleep(0.1)
    assert Counter(record["tier"] for record in records) == {"small": 1, "medium": 1, "large": 1}, records
    assert len({record["call_id"] for record in records}) == 3
    assert len(provider_calls()) - first_call_count == 3
    for record in records:
        allowed = {
            row["litellm_params"]["model"].removeprefix("openai/")
            for row in deployments if row["model_name"] == record["tier"]
        }
        assert record["model"].removeprefix("openai/") in allowed, record
        assert record["response_model"] == record["tier"], record
        assert abs(Decimal(str(record["cost_usd"])) - Decimal("0.000005")) < Decimal("0.000000001"), record
        assert (record["input_tokens"], record["output_tokens"]) == (1, 1), record
        assert record["subtask_id"] == f"fixture-{record['tier']}" and record["attempt"] == 1
        assert record["run_name"] == "t05-fixture" and record["session_id"] == "fixture-session"
        assert record["tags"] == ["fixture", record["tier"]]
        print(json.dumps(record, sort_keys=True))


if __name__ == "__main__":
    probe(audit())
