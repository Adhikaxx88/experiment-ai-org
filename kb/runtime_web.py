"""Project persistence and runtime lifecycle for the disposable T19 browser fixture."""

from concurrent.futures import Future
from dataclasses import dataclass
from decimal import Decimal
import json
from threading import Lock, Thread
from uuid import uuid5

from kb.fixture import ingest, initialize, search
from kb.web_fixture import Fixture


CASES = ("pass", "budget", "model-limit", "tool-limit", "manual", "combined-fail", "invalid-plan")
SEED_TEXT = "T19 retained seed"
DB = "postgresql://fixture:fixture@postgres:5432/fixture"


def tested_commit(status, integration):
    if status == "passed" and integration and integration.combined_passed:
        return integration.tested_commit
    return None


@dataclass
class ActiveRun:
    project: str
    id: object
    case: str
    handle: object
    finalizer: Future


class RuntimeWeb:
    document = Fixture.document

    def __init__(self, db, root):
        from gateway.cost_trace import create_ledger

        self.db, self.root = db, root
        self.runs = {}
        initialize(db)
        create_ledger(db)
        db.execute("""
            CREATE TABLE gateway_t09.coordinator_links (
                ledger_id uuid PRIMARY KEY REFERENCES gateway_t09.attempts(id),
                logical_attempt_id uuid NOT NULL, role text NOT NULL,
                evaluator_attempt integer, response_status text NOT NULL
            );
            CREATE TABLE web_runtime_results (
                project text NOT NULL, id uuid NOT NULL, view jsonb NOT NULL,
                PRIMARY KEY (project, id), FOREIGN KEY (project, id) REFERENCES kb_runs(project, id)
            );
        """)

    def submit(self, project, task, case):
        import psycopg
        from executor.integration_probe import configured_repo, git
        from orchestrator.coordinator_probe import Audit, fake
        from orchestrator.runtime import CallLimits, integrate_fixture, start_fixture

        if any(not run.finalizer.done() for run in self.runs.values()):
            raise ValueError("Wait for the active fixture run to finish")
        # Setup embeddings are outside the counters used to prove the budget refusal.
        matching = search(self.db, project, task)
        context = next((body for _, body, run, _ in matching
                        if run is None and not body.startswith(SEED_TEXT)), None)
        opening = Decimal("1.98" if case == "budget" else "0")
        worker_db = psycopg.connect(DB, autocommit=True)
        try:
            audit = Audit(worker_db, task, str(opening))
            run_root = self.root / str(audit.run.id)
            run_root.mkdir()
            repo, base = configured_repo(run_root)
            seed = None
            if case in ("budget", "model-limit", "tool-limit", "manual"):
                marker = SEED_TEXT + " " + str(audit.run.id)
                git(repo, "switch", "-c", "fixture/retained-seed")
                (repo / "seed.txt").write_text(marker, encoding="utf-8")
                git(repo, "add", "--", "seed.txt")
                git(repo, "commit", "-m", "Seed retained work")
                seed = {"commit": git(repo, "rev-parse", "HEAD"),
                        "entry": ingest(self.db, project, marker), "body": marker}
                git(repo, "switch", "main")

            fake("reset")
            before = (len(fake("calls")), len(fake("embeddings")))
            receipt_lock = Lock()

            def transport(alias, messages, maximum):
                payload = json.loads(messages[-1]["content"])
                if case == "budget":
                    assert payload["role"] == "planning"
                    maximum = 100  # The pinned synthetic output rate reserves USD 0.05.
                if case == "manual" and payload["role"] == "evaluator":
                    payload["t19_hold"] = True
                if case == "invalid-plan":
                    payload["t19_invalid_plan"] = True
                if case == "combined-fail":
                    payload["t19_combined_fail"] = True
                return audit.transport(alias, [{"role": "user", "content": json.dumps(payload)}], maximum)

            def record_paid(call):
                with receipt_lock:
                    return audit.record(call.receipt, call.task_id, call.logical_attempt_id, call.role,
                                        call.tier, call.attempt_no, call.evaluator_attempt, call.status)

            limits = {"model-limit": CallLimits(model=1), "tool-limit": CallLimits(tool=1)}.get(case, CallLimits())
            handle = start_fixture(audit.run.id, repo, run_root, base, goal=task, transport=transport,
                                   record_paid=record_paid, integrate=integrate_fixture, kb_context=context,
                                   opening_spend=opening, limits=limits)
        except Exception:
            worker_db.close()
            raise
        run = ActiveRun(project, audit.run.id, case, handle, Future())
        self.runs[run.id] = run

        def finalize():
            try:
                with worker_db:
                    final = handle.wait()
                    assert final.run_id == run.id and final.goal == task and not final.unsettled, final
                    delta = [len(fake("calls")) - before[0], len(fake("embeddings")) - before[1]]
                    if final.paid:
                        audit.verify(len(final.paid))
                        planner = fake("calls")[before[0]]["payload"]
                        assert planner["submitted_goal"] == task and planner.get("kb_context") == context
                        calls = fake("calls")[before[0]:]
                        assert all(context in call["payload"]["context"] for call in calls
                                   if context and call["payload"]["role"] == "execution")
                    if case == "budget":
                        assert delta == [0, 0] and not final.paid and not audit.expected, delta
                    assert git(repo, "rev-parse", "refs/heads/main") == base
                    assert all(git(repo, "rev-parse", artifact.branch) == artifact.commit
                               for _, artifact in final.retained)
                    if seed:
                        assert git(repo, "rev-parse", "fixture/retained-seed") == seed["commit"]
                        assert git(repo, "show", seed["commit"] + ":seed.txt") == seed["body"]
                        row = worker_db.execute(
                            "SELECT body FROM kb_chunks WHERE project = %s AND id = %s",
                            (project, seed["entry"]),
                        ).fetchone()
                        assert row == (seed["body"],)
                    self.persist(worker_db, run, final, delta, seed)
                run.finalizer.set_result(None)
            except Exception as error:
                run.finalizer.set_exception(error)
                raise

        Thread(target=finalize, name=f"finalize-{run.id}", daemon=True).start()
        return {"id": str(run.id)}

    def stored(self, project):
        return [view for view, in self.db.execute(
            "SELECT view FROM web_runtime_results WHERE project = %s ORDER BY id", (project,)
        ).fetchall()]

    def stop(self, project, run_id):
        from orchestrator.coordinator_probe import fake
        from uuid import UUID

        run = self.runs.get(UUID(run_id))
        if run is None or run.project != project:
            raise ValueError("Run does not belong to this project")
        run.handle.stop()
        acknowledged = run.handle.snapshot().stop_reason
        if run.case == "manual" and acknowledged == "user":
            fake("release")
        return {"id": run_id, "acknowledged": acknowledged}

    def project_view(self, project, query, *, runs_only=False):
        from orchestrator.coordinator_probe import fake

        results = self.stored(project)
        by_id = {view["id"]: view for view in results}
        views = []
        for run in self.runs.values():
            if run.project != project:
                continue
            if str(run.id) in by_id:
                views.append(by_id[str(run.id)])
                continue
            if run.finalizer.done() and run.finalizer.exception():
                raise ValueError("Fixture finalization failed; inspect agent logs")
            snapshot = run.handle.snapshot()
            view = self.project_run(run, snapshot, terminal=False)
            view["stop_ready"] = run.case != "manual" or fake("entered")
            views.append(view)
        rows = [] if runs_only else search(self.db, project, query or "All project entries")
        return {
            "entries": [{"id": str(entry), "body": body, "run_id": str(run) if run else None}
                        for entry, body, run, _ in rows if query.casefold() in body.casefold()],
            "runs": views,
            "queue": [{"id": view["id"], "branch": view["branch"], "commit": view["commit"]}
                      for view in results if view["queued"]],
        }

    def project_run(self, run, snapshot, *, terminal, seed=None):
        commit = tested_commit(snapshot.status, snapshot.integration) if terminal else None
        artifacts = [{"task_id": str(task_id), "branch": item.branch, "commit": item.commit,
                      "files": list(item.changed_files)} for task_id, item in snapshot.retained]
        if not terminal:
            summary = ("Stop acknowledged; draining admitted work." if snapshot.stop_reason
                       else "Runtime is working.")
        elif commit:
            summary = "Combined calculator tests passed at " + commit
        elif snapshot.stop_reason:
            summary = "Runtime stopped: " + snapshot.stop_reason
        else:
            detail = snapshot.error or (snapshot.integration.detail if snapshot.integration else None)
            summary = "Runtime failed." + (" " + detail if detail else "")
        return {"id": str(run.id), "task": snapshot.goal, "status": snapshot.status if terminal else "running",
                "summary": summary, "cost_usd": str(snapshot.cost_usd),
                "total_spend": str(snapshot.total_spend), "opening_spend": str(snapshot.opening_spend),
                "stop_reason": snapshot.stop_reason, "queued": commit is not None,
                "retained": bool(artifacts or seed), "branch": artifacts[-1]["branch"] if artifacts else "",
                "commit": commit or "", "artifacts": artifacts,
                "model_calls": snapshot.model_calls, "tool_calls": snapshot.tool_calls,
                "model_limit": snapshot.limits.model, "tool_limit": snapshot.limits.tool,
                "paid": len(snapshot.paid), "stop_ready": False}

    def persist(self, db, run, snapshot, delta, seed):
        from psycopg.types.json import Jsonb

        view = self.project_run(run, snapshot, terminal=True, seed=seed)
        assert snapshot.status != "passed" or view["queued"], snapshot
        view["fake_completions"], view["fake_embeddings"] = delta
        view["seed"] = {"commit": seed["commit"], "entry": str(seed["entry"])} if seed else None
        ids = [uuid5(run.id, call.receipt.native_request_id) for call, _ in snapshot.paid]
        view["trace_ids"] = [str(item) for item in ids]
        paths = sorted({path for artifact in view["artifacts"] for path in artifact["files"]})
        with db.transaction():
            db.execute("INSERT INTO kb_runs VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                       (run.project, run.id, view["task"], view["summary"], paths,
                        snapshot.status == "passed", snapshot.cost_usd, ids))
            ingest(db, run.project, view["task"] + "\n" + view["summary"], run.id)
            db.execute("INSERT INTO web_runtime_results VALUES (%s, %s, %s)",
                       (run.project, run.id, Jsonb(view)))
