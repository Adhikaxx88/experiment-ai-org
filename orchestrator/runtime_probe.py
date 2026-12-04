"""Exercise T19 runtime against the local proxy and disposable calculator repos."""

from argparse import ArgumentParser
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import psycopg
from executor.integration_probe import configured_repo, git
from gateway.cost_trace import create_ledger

from orchestrator.coordinator_probe import Audit, fake
from orchestrator.runtime import CallLimits, integrate_fixture, start_fixture


RULE = "For the calculator, use Python 3.12 and put code in src/."


class Clock:
    value = 0

    def __call__(self):
        return self.value


def verify_case(root, db, case):
    repo, base = configured_repo(root)
    audit = Audit(db, case, "1.98" if case == "budget" else "0")
    clock = Clock()
    batches = []

    def transport(alias, messages, maximum):
        payload = json.loads(messages[-1]["content"])
        if case == "budget":
            assert payload["role"] == "planning"
            maximum = 100
        if case == "invalid-plan":
            assert payload["role"] == "planning"
            payload["t19_invalid_plan"] = True
            messages = [{"role": "user", "content": json.dumps(payload)}]
        if case == "user" and payload["role"] == "evaluator":
            payload["t19_hold"] = True
            messages = [{"role": "user", "content": json.dumps(payload)}]
        return audit.transport(alias, messages, maximum)

    def record_paid(call):
        return audit.record(call.receipt, call.task_id, call.logical_attempt_id, call.role,
                            call.tier, call.attempt_no, call.evaluator_attempt, call.status)

    def integrate(batch):
        batches.append(batch)
        assert batch.run_id == audit.run.id and batch.repository == repo and batch.run_base == base
        a, b, c = batch.tasks
        assert [task.status for task in batch.tasks] == ["succeeded"] * 3
        assert [task.depends_on for task in batch.tasks] == [(), (a.id,), (b.id,)]
        parent = base
        for task_id, artifact in batch.artifacts:
            assert git(repo, "rev-parse", artifact.branch) == artifact.commit
            assert git(repo, "rev-parse", f"{artifact.commit}^") == parent
            assert artifact.base == parent
            parent = artifact.commit
        assert tuple(task_id for task_id, _ in batch.artifacts) == (a.id, b.id, c.id)
        return integrate_fixture(batch)

    def observe(event):
        if case == "watchdog":
            expired = sum(item.name == "watchdog_expired" for item in observed)
            if ((expired == 0 and event.name == "attempt_started")
                    or (expired == 1 and event.name == "tool_completed" and event.detail == "build_lint")):
                clock.value += 180
        observed.append(event)

    observed = []
    limits = {
        "model-limit": CallLimits(model=1), "tool-limit": CallLimits(tool=1),
    }.get(case, CallLimits())
    handle = start_fixture(
        audit.run.id, repo, root, base, goal="Build my calculator.", transport=transport, record_paid=record_paid,
        integrate=integrate, kb_context=RULE, opening_spend=audit.opening, limits=limits, clock=clock, observe=observe,
    )
    if case == "user":
        try:
            deadline = monotonic() + 95
            while not fake("entered"):
                assert monotonic() < deadline and handle.snapshot().status == "running"
                sleep(0.1)
            handle.stop()
            assert handle.snapshot().stop_reason == "user"
        finally:
            fake("release")
    view = handle.wait(160)
    assert view.goal == "Build my calculator." and view.opening_spend == audit.opening
    assert view.total_spend == view.opening_spend + view.cost_usd
    expected_paid = {"pass": 5, "budget": 0, "model-limit": 1,
                     "tool-limit": 1, "user": 5, "watchdog": 6, "invalid-plan": 1}[case]
    assert len(view.paid) == expected_paid, (case, view.error, view.paid)
    if expected_paid:
        audit.verify(expected_paid)
        planner = fake("calls")[audit.calls_before]["payload"]
        assert planner["submitted_goal"] == view.goal and planner["kb_context"] == RULE
    else:
        assert len(fake("calls")) == audit.calls_before
        assert db.execute("SELECT count(*) FROM gateway_t09.attempts WHERE run_id=%s",
                          (audit.run.id,)).fetchone() == (0,)
        print("budget: USD 1.98 opening + USD 0.05 reservation > USD 2.00; provider dispatches=0")
    if case in ("pass", "watchdog"):
        assert view.status == "passed" and view.stop_reason is None and view.integration.combined_passed, view
        assert len(view.passing) == len(view.retained) == 3 and len(batches) == 1
        assert (view.limits.model, view.limits.tool) == (40, 100)
        assert any(event.detail.startswith("receipt:") for event in view.events if event.name == "progress")
        assert any(event.detail.startswith("commit:") for event in view.events if event.name == "progress")
        assert any(event.detail.startswith("check:") for event in view.events if event.name == "progress")
        if case == "watchdog":
            a = view.tasks[0]
            attempts = [(event.tier, event.attempt_no) for event in view.events
                        if event.name == "attempt_started" and event.task_id == a.id]
            assert attempts == [("small", 1), ("small", 2), ("medium", 3)], attempts
            expired = [event for event in view.events if event.name == "watchdog_expired"]
            assert [(event.attempt_no, event.detail) for event in expired] == [
                (1, "no_progress"), (2, "no_progress"),
            ]
            assert any(event.name == "tool_completed" and event.detail == "build_lint"
                       for event in view.events[:view.events.index(expired[1])])
    elif case == "invalid-plan":
        assert view.status == "failed" and view.stop_reason is None and view.error, view
        assert view.paid[0][0].status == "invalid_response"
        assert not view.tasks and not batches and view.model_calls == 1 and view.tool_calls == 0
    else:
        reason = "limit" if case.endswith("-limit") else case
        assert (view.status, view.stop_reason) == ("stopped", reason), view
        assert not batches and not any(event.name == "watchdog_expired" for event in view.events)
        assert all(event.attempt_no == 1 for event in view.events if event.name == "attempt_started")
        if case == "model-limit":
            assert view.model_calls == 1
        elif case == "tool-limit":
            assert view.tool_calls == 1
        elif case == "user":
            assert [task.status for task in view.tasks] == ["succeeded", "succeeded", "cancelled"]
            assert len(view.passing) == 2 and len(view.retained) == 3
            assert view.calls[-1].role == "evaluator" and view.calls[-1].receipt is not None
            for _, artifact in view.retained:
                assert git(repo, "rev-parse", artifact.branch) == artifact.commit
    assert git(repo, "rev-parse", "refs/heads/main") == base
    assert not list(root.glob("t14-check-*"))
    print(f"{case}: status={view.status} stop_reason={view.stop_reason} "
          f"model={view.model_calls} tool={view.tool_calls} retained={len(view.retained)} "
          f"paid={len(view.paid)} USD={sum((cost for _, cost in view.paid), Decimal('0'))}")


def main():
    parser = ArgumentParser(description=__doc__)
    cases = ("pass", "budget", "model-limit", "tool-limit", "user", "watchdog", "invalid-plan")
    parser.add_argument("--case", choices=cases)
    case = parser.parse_args().case
    with TemporaryDirectory(prefix="t19-calculator-") as directory:
        with psycopg.connect("postgresql://fixture:fixture@postgres:5432/fixture", autocommit=True) as db:
            create_ledger(db)
            db.execute("""
                CREATE TABLE gateway_t09.coordinator_links (
                    ledger_id uuid PRIMARY KEY REFERENCES gateway_t09.attempts(id),
                    logical_attempt_id uuid NOT NULL, role text NOT NULL,
                    evaluator_attempt integer, response_status text NOT NULL
                )
            """)
            for case_name in ((case,) if case else cases):
                root = Path(directory) / case_name
                root.mkdir()
                verify_case(root, db, case_name)
            if case is None:
                assert db.execute('SELECT count(*) FROM "LiteLLM_SpendLogs" WHERE spend > 0').fetchone() == (19,)
    assert not Path(directory).exists()
    print("T19 runtime cases passed; disposable calculator repositories removed.")


if __name__ == "__main__":
    main()
