"""Exercise the T17-a fixture against actual project-scoped pgvector queries."""

from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import psycopg

from executor.integration_probe import configured_repo
from gateway.cost_trace import create_ledger
from orchestrator.coordinator import Coordinator, calculator_specs, plan_calculator
from orchestrator.coordinator_probe import Audit, RUBRIC, STAGES, fake
from orchestrator.fixture import NESTED_CALCULATOR_PATH, calculator_request

from kb.fixture import ALIAS, WIDTH, ingest, initialize, read_run, search, verify_commit


RULE = "For the calculator, use Python 3.12 and put code in src/."
QUERY = "Build a calculator with four operations."


def calculator(db, root, context):
    audit = Audit(db, QUERY)
    repo, base = configured_repo(root)

    def planning_transport(alias, messages, maximum):
        payload = json.loads(messages[-1]["content"])
        payload["kb_context"] = context
        return audit.transport(alias, [{"role": "user", "content": json.dumps(payload)}], maximum)

    request = calculator_request(nested=True)
    request = replace(request, outcomes=(*request.outcomes[:-1],
                                         replace(request.outcomes[-1], rubric=RUBRIC)))
    parsed = plan_calculator(audit.run.id, request, planning_transport, audit.record_plan)
    planned_specs = calculator_specs(parsed.subtasks, nested=True)
    specs = tuple((replace(task, context=(*task.context, context)), files, checks)
                  for task, files, checks in planned_specs)
    expected = ((NESTED_CALCULATOR_PATH,), (NESTED_CALCULATOR_PATH,), ("test_calculator.py",))
    assert tuple(files for _, files, _ in specs) == expected
    coordinator = Coordinator(audit.run.id, specs, repo, root, base, audit.transport)
    parent = base
    coordinator.scheduler.step()
    for task, files, _ in specs:
        assert coordinator.scheduler.active == (task.id,)
        result = coordinator.execute(task.id)
        assert result.quality.status == "passed", result.quality
        assert result.quality.checks == STAGES and result.artifact is not None, result
        verify_commit(repo, result.artifact, parent, files)
        parent = result.artifact.commit
        coordinator.report(task.id, result)
        audit.record_result(result)
    assert not coordinator.scheduler.active
    assert all(task.status == "succeeded" for task in coordinator.scheduler.subtasks)

    calls = [call["payload"] for call in fake("calls") if call["payload"]["run_id"] == str(audit.run.id)]
    planner, = [call for call in calls if call["role"] == "planning"]
    executions = [call for call in calls if call["role"] == "execution"]
    assert planner["kb_context"] == context
    assert len(executions) == 3 and all(context in call["context"] for call in executions)
    print(f"Planner and {len(executions)} executions received retrieved rule: {context}")

    audit.verify(5)
    final_task, _, _ = specs[-1]
    checkout = root / str(final_task.id)
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout,
                                   text=True).strip() == parent
    assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=checkout)
    assert not (checkout / "calculator.py").exists()
    assert sys.version_info[:2] == (3, 12)
    subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "test_calculator"],
                   cwd=checkout, check=True)
    print(f"Python {sys.version.split()[0]} passed tests against {NESTED_CALCULATOR_PATH} at {parent}")
    cost = sum(value[1] for value in audit.expected.values())
    assert cost == Decimal("0.0025"), cost
    return audit.run.id, NESTED_CALCULATOR_PATH, cost, [
        value[0].id for value in audit.expected.values()
    ]


def verify(db, root):
    initialize(db)
    create_ledger(db)
    db.execute("""
        CREATE TABLE gateway_t09.coordinator_links (
            ledger_id uuid PRIMARY KEY REFERENCES gateway_t09.attempts(id),
            logical_attempt_id uuid NOT NULL, role text NOT NULL,
            evaluator_attempt integer, response_status text NOT NULL
        )
    """)
    document = ingest(db, "A", RULE)
    decoy_text = "Project B calculator uses its own rules."
    decoy = ingest(db, "B", decoy_text)
    matching, = search(db, "A", QUERY)
    assert matching == (document, RULE, None, WIDTH), matching
    run_id, path, cost, trace_ids = calculator(db, root, matching[1])

    summary = "Calculator passed operations and division-by-zero checks."
    record = (QUERY, summary, [path], True, cost, trace_ids)
    with db.transaction():
        db.execute("INSERT INTO kb_runs VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                   ("A", run_id, *record))
        result_chunk = ingest(db, "A", summary, run_id)
    assert db.execute("SELECT project, id FROM kb_runs").fetchall() == [("A", run_id)]
    assert read_run(db, "A", run_id) == record
    assert read_run(db, "B", run_id) is None
    a_rows = search(db, "A", QUERY)
    b_rows = search(db, "B", QUERY)
    assert set(a_rows) == {
        (document, RULE, None, WIDTH), (result_chunk, summary, run_id, WIDTH)
    }
    assert b_rows == [(decoy, decoy_text, None, WIDTH)], b_rows
    vectors = db.execute("""
        SELECT DISTINCT pg_typeof(embedding)::text, vector_dims(embedding)
        FROM kb_chunks
    """).fetchall()
    assert vectors == [("vector", WIDTH)], vectors
    inputs = [RULE, decoy_text, QUERY, summary, QUERY, QUERY]
    assert fake("embeddings") == [
        {"model": "fixture-kb-embedding", "input": [item]} for item in inputs
    ]
    print(f"Embedding alias={ALIAS} provider_requests={len(inputs)} shape=vector({WIDTH})")
    print(f"A queried document={document} result_chunk={result_chunk} run={run_id}; "
          f"B queried chunk={decoy}, A run lookup=None")
    print(f"Persisted record path={path} passed=True synthetic_USD={cost} trace_ids={trace_ids}")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="kb-t17a-") as directory:
        with psycopg.connect("postgresql://fixture:fixture@postgres:5432/fixture", autocommit=True) as db:
            verify(db, Path(directory))
    assert not Path(directory).exists()
    print("T17-a passed; disposable calculator repository and artifact removed.")
