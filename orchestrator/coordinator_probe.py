"""Run and reconcile the integrated T14 calculator fixture."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.request import urlopen
from uuid import uuid4, uuid5

import psycopg
from contracts import Attempt, RunRecord
from langsmith import Client

from executor.integration_probe import (
    OPERATIONS, ZERO, checks, configured_repo, git, settle,
)
from executor.quality_probe import GATEWAY, assert_seeded_budget, seed_budget
from gateway.budget import BudgetExceeded, GatewayBudget
from gateway.cost_trace import TraceContext, create_ledger, record_attempt
from gateway.transport import RunTransport

from orchestrator.coordinator import Coordinator, ReceiptIndex, plan_calculator
from orchestrator.fixture import CALCULATOR


MODELS = ["small", "medium", "large", "evaluator-medium"]
CAP = Decimal("2.00")
RUBRIC = "Review whether each calculator operation and division by zero has a test."
STAGES = ("patch_scope", "build_lint", "done_when", "regression")


def read_json(url):
    with urlopen(url, timeout=5) as response:
        return json.load(response)


def fake(path):
    return read_json(f"http://fake:8000/{path}")


def request_with_rubric():
    return replace(CALCULATOR, outcomes=(
        *CALCULATOR.outcomes[:-1], replace(CALCULATOR.outcomes[-1], rubric=RUBRIC),
    ))


class SeededGateway(GatewayBudget):
    def __init__(self, opening):
        self.opening = opening
        super().__init__("http://proxy:4000", "sk-local-t12-fixture")

    def create_run_key(self, run, models, cap):
        key = seed_budget(models, run.id, self.opening, cap)
        assert_seeded_budget(key, self.opening)
        return key


class CorrelatedTrace:
    def __init__(self, client, correlation):
        self.client, self.correlation = client, correlation

    def create_run(self, **span):
        span["extra"]["metadata"].update(self.correlation)
        self.client.create_run(**span)


class Audit:
    def __init__(self, db, name, opening="0"):
        self.db, self.opening = db, Decimal(opening)
        self.run = RunRecord(uuid4(), name)
        gateway = SeededGateway(self.opening) if self.opening else GATEWAY
        self.transport = RunTransport(gateway, self.run, MODELS, CAP)
        self.client = Client(
            api_url="http://trace:8000", api_key="local-trace-fixture",
            auto_batch_tracing=False, omit_traced_runtime_info=True,
        )
        self.index = ReceiptIndex(self.run.id)
        self.expected = {}
        self.start = datetime.now(UTC)
        self.calls_before = len(fake("calls"))

    def record_plan(self, receipt):
        planning_id = uuid5(self.run.id, "planning")
        return self.record(receipt, planning_id, planning_id, "planning", "large", 1, None,
                           "completed")

    def record_result(self, result):
        for call in result.calls:
            if call.receipt is None:
                assert call.status == "budget_refused", call
                continue
            self.record(call.receipt, call.subtask_id, call.attempt_id, call.role,
                        call.tier, call.attempt_no, call.evaluator_attempt, call.status)

    def record(self, receipt, task_id, parent_id, role, tier, number, evaluator, status):
        correlation = {
            "logical_attempt_id": str(parent_id), "role": role, "attempt": number,
            "evaluator_attempt": evaluator, "response_status": status,
        }
        record_id = self.index.add(receipt.native_request_id, (receipt, task_id, tier, correlation))
        if record_id is None:
            return self.expected[receipt.native_request_id][1]
        cost = settle(self.db, self.transport, receipt)
        attempt = Attempt(record_id, task_id, number, tier,
                          "failed" if status == "invalid_response" else "succeeded",
                          receipt.routed_model, cost)
        usage = dict(input_tokens=receipt.input_tokens, output_tokens=receipt.output_tokens,
                     total_tokens=receipt.total_tokens)
        record_attempt(
            self.db, CorrelatedTrace(self.client, correlation), self.run, attempt,
            self.opening, usage, TraceContext(self.run.id, ["t14", "fake-provider"],
                                               self.start, datetime.now(UTC)), receipt=receipt,
        )
        self.db.execute(
            """INSERT INTO gateway_t09.coordinator_links
               (ledger_id, logical_attempt_id, role, evaluator_attempt, response_status)
               VALUES (%s, %s, %s, %s, %s)""",
            (record_id, parent_id, role, evaluator, status),
        )
        self.expected[receipt.native_request_id] = (attempt, cost, receipt, usage, correlation)
        print(f"receipt role={role} logical={parent_id} ledger_span={record_id} "
              f"native={receipt.native_request_id} status={status} USD={cost}")
        return cost

    def verify(self, paid_count):
        observed = fake("calls")[self.calls_before:]
        assert len(observed) == len(self.expected) == paid_count
        assert all(call["payload"]["run_id"] == str(self.run.id) for call in observed)
        assert {call["native_id"] for call in observed} == self.expected.keys()
        for call in observed:
            attempt, _, receipt, _, link = self.expected[call["native_id"]]
            payload = call["payload"]
            assert f"openai/{call['model']}" == receipt.routed_model
            assert payload["role"] == link["role"]
            if payload["role"] != "planning":
                assert payload["attempt_id"] == link["logical_attempt_id"]
                assert payload["task_id"] == str(attempt.subtask_id)
                assert payload["attempt_no"] == attempt.attempt_no
                assert payload["evaluator_attempt"] == link["evaluator_attempt"]
        rows = self.db.execute("""
            SELECT id, native_request_id, subtask_id, routed_model, tier, attempt_no,
                   cost_usd, input_tokens, output_tokens, total_tokens
            FROM gateway_t09.attempts WHERE run_id = %s
        """, (self.run.id,)).fetchall()
        assert len(rows) == paid_count
        assert {row[1] for row in rows} == self.expected.keys()
        for row in rows:
            attempt, cost, receipt, usage, _ = self.expected[row[1]]
            assert row == (attempt.id, receipt.native_request_id, attempt.subtask_id,
                           receipt.routed_model, attempt.tier, attempt.attempt_no, cost,
                           *usage.values()), row
        links = self.db.execute("""
            SELECT l.ledger_id, l.logical_attempt_id::text, l.role,
                   l.evaluator_attempt, l.response_status
            FROM gateway_t09.coordinator_links l
            JOIN gateway_t09.attempts a ON a.id = l.ledger_id WHERE a.run_id = %s
        """, (self.run.id,)).fetchall()
        assert set(links) == {
            (attempt.id, link["logical_attempt_id"], link["role"],
             link["evaluator_attempt"], link["response_status"])
            for attempt, _, _, _, link in self.expected.values()
        }
        ids = list(self.expected)
        native_rows = self.db.execute(
            'SELECT request_id, api_key, spend FROM "LiteLLM_SpendLogs" WHERE request_id = ANY(%s)',
            (ids,),
        ).fetchall()
        assert len(native_rows) == paid_count and len({row[1] for row in native_rows}) == 1
        assert {row[0]: Decimal(str(row[2])) for row in native_rows} == {
            native: value[1] for native, value in self.expected.items()
        }
        spans = [span for span in read_json("http://trace:8000/captured")
                 if span["session_id"] == str(self.run.id)]
        assert len(spans) == paid_count
        for span in spans:
            metadata = span["extra"]["metadata"]
            attempt, cost, receipt, usage, correlation = self.expected[metadata["native_request_id"]]
            assert span["id"] == str(attempt.id)
            assert span["outputs"]["usage_metadata"] == usage
            assert metadata["run_id"] == str(self.run.id)
            assert all(metadata.get(key) == value for key, value in correlation.items())
            assert span["inputs"]["model"] == receipt.routed_model
            assert Decimal(metadata["cost_usd"]) == cost
        assert len({span["id"] for span in spans}) == paid_count
        total = self.opening + sum(value[1] for value in self.expected.values())
        stored_opening, = self.db.execute(
            "SELECT opening_spend FROM gateway_t09.runs WHERE id = %s", (self.run.id,),
        ).fetchone()
        assert stored_opening == self.opening and total <= CAP
        print(f"{self.run.goal}: opening={self.opening} cap={CAP} native={paid_count} "
              f"ledger={len(rows)} spans={len(spans)} total={total}")


def specs(tasks):
    a, b, c = tasks
    return (
        (a, ("calculator.py",), checks(OPERATIONS)),
        (b, ("calculator.py",), checks(ZERO, OPERATIONS)),
        (c, ("test_calculator.py",), checks("", OPERATIONS + "\n" + ZERO, tests=True)),
    )


def overlay(transport, *, retry=False, short_execution=False, hold_task=None):
    def complete(alias, messages, maximum):
        payload = json.loads(messages[-1]["content"])
        if payload["role"] == "execution":
            if retry and payload["goal"] == CALCULATOR.outcomes[1].goal:
                payload["exercise_retry"] = True
            if short_execution:
                maximum = 20
            if payload["task_id"] == str(hold_task):
                payload["hold"] = True
        return transport(alias, [{"role": "user", "content": json.dumps(payload)}], maximum)
    return complete


def verify_chain(root, db, *, refuse_evaluator=False):
    audit = Audit(db, "evaluator-refusal" if refuse_evaluator else "calculator-A-B-C",
                  "1.98" if refuse_evaluator else "0")
    repo, base = configured_repo(root)
    parsed = plan_calculator(audit.run.id, request_with_rubric(), audit.transport, audit.record_plan)
    assert parsed.cost_usd["planning"] == Decimal("0.0005")
    tasks = parsed.subtasks
    assert [task.tier for task in tasks] == ["small", "small", "medium"]
    transport = overlay(audit.transport, retry=not refuse_evaluator, short_execution=refuse_evaluator)
    coordinator = Coordinator(audit.run.id, specs(tasks), repo, root, base, transport)
    coordinator.scheduler.step()
    results = []
    parent_commit = base
    for index, (task, files, _) in enumerate(specs(tasks)):
        assert coordinator.scheduler.active == (task.id,)
        result = coordinator.execute(task.id)
        assert result.artifact and result.artifact.base == parent_commit
        assert result.quality.checks == STAGES
        first_call = result.calls[0]
        assert first_call.tier == task.tier and first_call.attempt_no == 1
        assert first_call.receipt.routed_model == f"openai/fixture-calculator-{task.tier}"
        assert result.artifact.changed_files == files
        parent_commit = result.artifact.commit
        assert git(repo, "rev-parse", result.artifact.branch) == parent_commit
        coordinator.report(task.id, result)
        audit.record_result(result)
        results.append(result)
        if not (refuse_evaluator and index == 2):
            assert result.quality.status == "passed"
            assert coordinator.passing[task.id] == result.artifact
    c = results[-1]
    execution, evaluator = c.calls
    assert execution.attempt_id == evaluator.attempt_id and evaluator.evaluator_attempt == 1
    assert coordinator.scheduler.active == ()
    if refuse_evaluator:
        assert c.quality.status == "stopped_budget" and not c.quality.failures
        assert evaluator.status == "budget_refused" and evaluator.receipt is None
        assert [task.status for task in coordinator.scheduler.subtasks] == [
            "succeeded", "succeeded", "cancelled",
        ]
        assert coordinator.scheduler.stop_reason == "budget"
        assert not git(root / str(tasks[-1].id), "status", "--porcelain")
        print("evaluator-refusal: 1.98 opening, 0.01 proposal hold, 0.05 evaluation refused; "
              "parent successes and committed C artifact retained")
    else:
        assert [call.tier for call in results[1].calls] == ["small", "small", "medium"]
        assert [call.status for call in results[1].calls] == [
            "invalid_response", "invalid_response", "completed",
        ]
        assert [call.attempt_no for call in results[1].calls] == [1, 2, 3]
        assert len(results[1].quality.failures) == 2
        assert c.quality.evaluations[0].verdict == "satisfied"
        assert evaluator.receipt.routed_model == "openai/fixture-grader-medium"
        assert audit.expected[execution.receipt.native_request_id][0].id != (
            audit.expected[evaluator.receipt.native_request_id][0].id
        )
    assert git(repo, "rev-parse", "refs/heads/main") == base
    print(json.dumps([asdict(entry) for entry in coordinator.scheduler.trace], default=str))
    audit.verify(4 if refuse_evaluator else 7)
    return tasks


def verify_exhausted(root, db):
    audit = Audit(db, "exhausted-large")
    repo, base = configured_repo(root)
    a, _, _ = plan_calculator(audit.run.id, CALCULATOR, audit.transport,
                              audit.record_plan).subtasks
    failed = replace(a, goal="Invalid fixture output")
    coordinator = Coordinator(audit.run.id, ((failed, ("calculator.py",), checks(OPERATIONS)),),
                              repo, root, base, audit.transport)
    coordinator.scheduler.step()
    result = coordinator.execute(failed.id)
    assert result.quality.status == "new_task" and result.artifact is None
    assert [call.tier for call in result.calls] == ["small", "small", "medium", "medium", "large", "large"]
    assert all(call.receipt and call.status == "invalid_response" for call in result.calls)
    coordinator.report(failed.id, result, followup_goal=a.goal)
    audit.record_result(result)
    original, followup = coordinator.scheduler.subtasks
    assert original.status == "failed" and followup.id != original.id
    assert coordinator.scheduler.active == (followup.id,)
    recovered = coordinator.execute(followup.id)
    assert recovered.quality.status == "passed" and recovered.artifact.base == base
    coordinator.report(followup.id, recovered)
    audit.record_result(recovered)
    audit.record_result(recovered)
    assert coordinator.scheduler.active == ()
    print(json.dumps([asdict(entry) for entry in coordinator.scheduler.trace], default=str))
    audit.verify(8)


def verify_concurrent(root, db, accepted_tasks):
    audit = Audit(db, "concurrent-hold", "1.95")
    repo, base = configured_repo(root)
    a, b, c = (replace(task, id=uuid4(), run_id=audit.run.id, rubric=None)
               for task in accepted_tasks)
    b = replace(b, depends_on=(a.id,))
    c = replace(c, depends_on=())
    transport = overlay(audit.transport, hold_task=a.id)
    coordinator = Coordinator(audit.run.id, specs((a, b, c)), repo, root, base, transport)
    coordinator.scheduler.step()
    assert coordinator.scheduler.active == (a.id, c.id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        admitted = pool.submit(coordinator.execute, a.id)
        try:
            deadline = monotonic() + 7
            while not fake("entered"):
                assert not admitted.done() and monotonic() < deadline
                sleep(0.05)
            refused = pool.submit(coordinator.execute, c.id).result(timeout=10)
            assert not admitted.done()
            assert refused.quality.status == "stopped_budget" and not refused.quality.failures
            assert refused.artifact is None and len(refused.calls) == 1
            assert refused.calls[0].status == "budget_refused" and refused.calls[0].receipt is None
            coordinator.report(c.id, refused)
            audit.record_result(refused)
            assert coordinator.scheduler.stop_reason == "budget" and not coordinator.scheduler.active
        finally:
            fake("release")
        settled = admitted.result(timeout=15)
    assert settled.quality.status == "passed"
    assert settled.artifact and git(repo, "rev-parse", settled.artifact.branch) == settled.artifact.commit
    coordinator.report(a.id, settled)
    audit.record_result(settled)
    assert [task.status for task in coordinator.scheduler.subtasks] == ["cancelled", "queued", "cancelled"]
    assert coordinator.scheduler.active == () and not coordinator.passing
    try:
        coordinator.complete("small", [], 100)
    except BudgetExceeded:
        pass
    else:
        raise AssertionError("Stopped coordinator admitted another provider call")
    assert fake("calls")[-1]["max_tokens"] == 100
    print("concurrent-hold: 1.95 opening, two 0.05 requests; one admitted and settled at "
          "0.0005, one refused; admitted artifact retained, dispatch closed")
    print(json.dumps([asdict(entry) for entry in coordinator.scheduler.trace], default=str))
    audit.verify(1)


def main():
    with TemporaryDirectory(prefix="orchestrator-t14-") as directory:
        with psycopg.connect("postgresql://fixture:fixture@postgres:5432/fixture", autocommit=True) as db:
            create_ledger(db)
            db.execute("""
                CREATE TABLE gateway_t09.coordinator_links (
                    ledger_id uuid PRIMARY KEY REFERENCES gateway_t09.attempts(id),
                    logical_attempt_id uuid NOT NULL,
                    role text NOT NULL,
                    evaluator_attempt integer,
                    response_status text NOT NULL
                )
            """)
            roots = {name: Path(directory) / name
                     for name in ("calculator", "evaluator", "exhausted", "concurrent")}
            for root in roots.values():
                root.mkdir()
            accepted_tasks = verify_chain(roots["calculator"], db)
            verify_chain(roots["evaluator"], db, refuse_evaluator=True)
            verify_exhausted(roots["exhausted"], db)
            verify_concurrent(roots["concurrent"], db, accepted_tasks)
            assert db.execute("""
                SELECT count(*), count(DISTINCT api_key) FROM "LiteLLM_SpendLogs" WHERE spend > 0
            """).fetchone() == (20, 4)
    assert not Path(directory).exists()
    print("T14 passed; disposable calculator repositories and artifacts cleaned up.")


if __name__ == "__main__":
    main()
