"""Project-scoped storage and Git artifact verification used only by T17-a."""

import json
from math import isfinite
import subprocess
from urllib.request import Request, urlopen
from uuid import uuid4


ALIAS = "kb-embedding-fixture"
WIDTH = 3


def vector(values):
    if len(values) != WIDTH or not all(isfinite(value) for value in values):
        raise ValueError("Expected three finite embedding components")
    return json.dumps(values, separators=(",", ":"), allow_nan=False)


def embed(text):
    request = Request(
        "http://proxy:4000/v1/embeddings",
        data=json.dumps({"model": ALIAS, "input": [text]}).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer sk-local-t12-fixture"},
    )
    with urlopen(request, timeout=20) as response:
        return vector(json.load(response)["data"][0]["embedding"])


def initialize(db):
    db.execute("CREATE EXTENSION IF NOT EXISTS vector")
    db.execute("""
        CREATE TABLE kb_runs (
            project text NOT NULL, id uuid NOT NULL, task text NOT NULL,
            summary text NOT NULL, files text[] NOT NULL, passed boolean NOT NULL,
            cost numeric NOT NULL, trace_ids uuid[] NOT NULL, PRIMARY KEY (project, id)
        );
        CREATE TABLE kb_chunks (
            project text NOT NULL, id uuid NOT NULL, body text NOT NULL,
            run_id uuid, embedding vector(3) NOT NULL, PRIMARY KEY (project, id),
            FOREIGN KEY (project, run_id) REFERENCES kb_runs(project, id)
        )
    """)


def ingest(db, project, body, run_id=None):
    chunk_id = uuid4()
    db.execute("INSERT INTO kb_chunks VALUES (%s, %s, %s, %s, %s::vector)",
               (project, chunk_id, body, run_id, embed(body)))
    return chunk_id


def search(db, project, text):
    return db.execute("""
        SELECT id, body, run_id, vector_dims(embedding)
        FROM kb_chunks WHERE project = %s ORDER BY embedding <=> %s::vector, id
    """, (project, embed(text))).fetchall()


def read_run(db, project, run_id):
    return db.execute("""
        SELECT task, summary, files, passed, cost, trace_ids
        FROM kb_runs WHERE project = %s AND id = %s
    """, (project, run_id)).fetchone()


def verify_commit(repo, artifact, parent, expected_paths):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).splitlines()

    commit = artifact.commit
    assert artifact.base == parent, (artifact.base, parent)
    assert git("rev-list", "--parents", "-n", "1", commit) == [f"{commit} {parent}"]
    tracked = git("ls-tree", "-r", "--name-only", commit)
    assert "calculator.py" not in tracked, f"Unexpected root calculator.py in {commit}"
    assert "src/calculator.py" in tracked, f"Missing nested calculator in {commit}"
    changed = git("diff-tree", "--no-commit-id", "--name-only", "-r", parent, commit)
    assert tuple(changed) == artifact.changed_files == expected_paths, (commit, changed, artifact)
    print(f"Verified artifact commit={commit} parent={parent} changed={changed}")
