import json
from decimal import Decimal
from time import monotonic, sleep
from urllib.request import Request, urlopen

from budget_probe import provider_calls
from tier_trace import TRACE


def main():
    baseline = len(provider_calls())
    previous = TRACE.read_text().splitlines() if TRACE.exists() else []
    request = Request(
        "http://frontend:8080/api/runs",
        data=json.dumps({
            "goal": "Implement an importable calculator add function.", "left": 19, "right": 23,
        }).encode(),
        headers={"Content-Type": "application/json", "Host": "localhost:8080"},
    )
    with urlopen(request, timeout=45) as response:
        assert response.status == 200
        body = json.load(response, parse_float=Decimal)
    assert set(body) == {"run", "output", "cost_usd", "trace"}
    assert body["output"] == {"function": "calculator.add", "operands": [19, 23], "result": 42}
    run = body["run"]
    subtask, = run["subtasks"]
    attempt, = run["attempts"]
    assert run["status"] == subtask["status"] == attempt["status"] == "succeeded"
    assert subtask["run_id"] == run["id"] and attempt["subtask_id"] == subtask["id"]
    assert subtask["tier"] == attempt["tier"] == "medium" and attempt["attempt_no"] == 1
    assert attempt["model"] == "medium"
    assert "add(19, 23) == 42" in subtask["done_when"]
    cost = body["cost_usd"]
    expected_cost = Decimal("0.000005")
    assert abs(Decimal(str(attempt["cost_usd"])) - expected_cost) < Decimal("1e-12")
    assert set(cost) == {"planning", "execution", "total"}
    for field in ("planning", "execution"):
        assert abs(Decimal(str(cost[field])) - expected_cost) < Decimal("1e-12"), cost
    assert abs(Decimal(str(cost["total"])) - 2 * expected_cost) < Decimal("1e-12"), cost

    trace = body["trace"]
    ids = (trace["planning_call_id"], trace["execution_call_id"])
    assert ids[0] != ids[1] and trace["session_id"] == run["id"]
    deadline = monotonic() + 10
    records = {}
    while len(records) < 2 and monotonic() < deadline:
        if TRACE.exists():
            records = {record["call_id"]: record for record in
                       map(json.loads, TRACE.read_text().splitlines()[len(previous):])
                       if record["session_id"] == run["id"]}
        sleep(0.05)
    assert set(records) == set(ids), records
    for call_id, tier, alias, model in zip(
        ids, ("large", "medium"), ("planner", "medium"),
        ("fixture-claude-opus-5-5", "fixture-deepseek-v4-pro"), strict=True,
    ):
        record = records[call_id]
        assert record["tier"] == tier and record["response_model"] == alias and record["model"] == model
        assert record["subtask_id"] == subtask["id"] and record["attempt"] == 1
        assert record["run_name"] == "t06-calculator" and record["tags"] == ["fixture", alias]
        assert (record["input_tokens"], record["output_tokens"]) == (1, 1)
        assert abs(Decimal(str(record["cost_usd"])) - expected_cost) < Decimal("1e-12")
    calls = provider_calls()[baseline:]
    assert [call["model"] for call in calls] == ["fixture-claude-opus-5-5", "fixture-deepseek-v4-pro"]
    print(json.dumps(body, indent=2, default=str))
    print(json.dumps({"provider_calls": calls, "local_traces": list(records.values())}, indent=2))


if __name__ == "__main__":
    main()
