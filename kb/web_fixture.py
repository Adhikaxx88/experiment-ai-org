"""Postgres and Git state for the disposable T18 web fixture."""

import subprocess
from uuid import uuid4

from kb.fixture import embed, ingest, initialize, search


PROJECTS = ("A", "B")
TERMINAL = {
    "pass": ("passed", "Fixture checks passed. Work was queued.", "0.0025"),
    "fail": ("failed", "Fixture checks failed. Work was retained.", "0.0015"),
    "manual": ("stopped", "Stopped manually. Work was retained.", "0.0005"),
}


def finish(run, *, stopped=False):
    if run["status"] != "running" or stopped != (run["outcome"] == "manual"):
        raise ValueError("Only an active manual fixture run can stop")
    status, summary, cost = TERMINAL[run["outcome"]]
    return {**run, "status": status, "summary": summary, "cost_usd": cost,
            "queued": run["outcome"] == "pass"}


class Fixture:
    def __init__(self, db, repo):
        self.db = db
        self.repo = repo
        self.runs = {}
        initialize(db)
        db.execute("""
            CREATE TABLE web_queue (
                project text NOT NULL, run_id uuid NOT NULL, branch text NOT NULL, commit_sha text NOT NULL,
                PRIMARY KEY (project, run_id), FOREIGN KEY (project, run_id) REFERENCES kb_runs(project, id)
            )
        """)
        self.git("init", "-qb", "fixture-base")
        self.git("config", "user.name", "T18 fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("commit", "-qm", "Fixture base", "--allow-empty")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def submit(self, project, task, outcome):
        run_id = str(uuid4())
        branch = f"fixture/{project}/{run_id}"
        self.git("switch", "-qc", branch, self.base)
        (self.repo / "work.txt").write_text(task + "\n", encoding="utf-8")
        self.git("add", "--", "work.txt")
        self.git("commit", "-qm", "Retain fixture work")
        run = {"id": run_id, "project": project, "task": task, "outcome": outcome,
               "status": "running", "summary": "Fixture work is ready. Use Stop run to finish.",
               "cost_usd": "0.0005", "queued": False,
               "branch": branch, "commit": self.git("rev-parse", "HEAD")}
        if outcome != "manual":
            run = self.save(finish(run))
        self.runs[run_id] = run
        return run

    def save(self, run):
        project, run_id = run["project"], run["id"]
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO kb_runs VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (project, run_id, run["task"], run["summary"], ["work.txt"],
                 run["status"] == "passed", run["cost_usd"], []),
            )
            ingest(self.db, project, run["task"] + "\n" + run["summary"], run_id)
            if run["queued"]:
                self.db.execute("INSERT INTO web_queue VALUES (%s, %s, %s, %s)",
                                (project, run_id, run["branch"], run["commit"]))
        return run

    def stop(self, project, run_id):
        run = self.runs.get(run_id)
        if run is None or run["project"] != project:
            raise ValueError("Run does not belong to this project")
        self.runs[run_id] = self.save(finish(run, stopped=True))
        return self.runs[run_id]

    def document(self, project, text, entry_id=None):
        if entry_id is None:
            return str(ingest(self.db, project, text))
        row = self.db.execute("""
            UPDATE kb_chunks SET body = %s, embedding = %s::vector
            WHERE project = %s AND id = %s AND run_id IS NULL RETURNING id
        """, (text, embed(text), project, entry_id)).fetchone()
        if row is None:
            raise ValueError("Document does not belong to this project")
        return str(row[0])

    def view(self, project, query):
        rows = search(self.db, project, query or "All project entries")
        queued = self.db.execute("""
            SELECT run_id, branch, commit_sha FROM web_queue WHERE project = %s
        """, (project,)).fetchall()
        runs = [run for run in self.runs.values() if run["project"] == project]
        return {
            "entries": [{"id": str(entry), "body": body, "run_id": str(run) if run else None}
                        for entry, body, run, _ in rows if query.casefold() in body.casefold()],
            "runs": [{**run, "retained": self.git("rev-parse", run["branch"]) == run["commit"]
                      and self.git("show", run["commit"] + ":work.txt") == run["task"]} for run in runs],
            "queue": [{"id": str(run), "branch": branch, "commit": commit}
                      for run, branch, commit in queued],
        }
