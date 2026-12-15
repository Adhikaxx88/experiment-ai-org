"""A durable per-call journal. Never automatically replays an uncertain send."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .tasks import canonical, digest

class Journal:
    def __init__(self, directory, manifest):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = self.directory / "checkpoint.sqlite3"
        fd = os.open(self.db, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        self.manifest = manifest
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS entries (seq INTEGER PRIMARY KEY, id TEXT UNIQUE, kind TEXT, status TEXT, body TEXT)")
        self.event("manifest", "manifest", manifest)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db, timeout=20, isolation_level="IMMEDIATE")
        try:
            with db:
                yield db
        finally:
            db.close()

    def event(self, key, kind, body):
        data = canonical(body)
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO entries(id,kind,status,body) VALUES(?,?,?,?)",
                       (key, kind, "completed", data))
            actual = db.execute("SELECT kind,status,body FROM entries WHERE id=?", (key,)).fetchone()
            if actual != (kind, "completed", data):
                raise ValueError(f"checkpoint evidence mismatch: {key}")

    def call(self, agent, key, role, payload, **kwargs):
        stamp = datetime.now(timezone.utc).isoformat()
        identity = digest([role, payload])
        with self.connect() as db:
            first = db.execute("INSERT OR IGNORE INTO entries(id,kind,status,body) VALUES(?,?,?,?)",
                               (key, "agent_call", "pending", canonical({"request_hash": identity, "role": role,
                                                                        "started_at": stamp}))).rowcount == 1
            if not first:
                status, raw = db.execute("SELECT status,body FROM entries WHERE id=?", (key,)).fetchone()
                body = json.loads(raw)
                if body["request_hash"] != identity or status != "completed":
                    raise RuntimeError(f"call requires review: {key}")
                return body["output"]
        # Keep pending if this call raises or the process dies. Never blind retry.
        output, usage = agent.call(role, payload, **kwargs)
        for idx, row in enumerate(usage):
            private = row.pop("transcript", None)
            if private is not None:
                path = self.directory / f"transcript-{digest([key, idx])[:24]}.json"
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    out.write(canonical(private) + "\\n")
                row["transcript_path"] = path.name
        body = {"request_hash": identity, "role": role, "started_at": stamp,
                "ended_at": datetime.now(timezone.utc).isoformat(), "output": output, "calls": usage}
        with self.connect() as db:
            db.execute("UPDATE entries SET status='completed',body=? WHERE id=?",
                       (canonical(body), key))
        return output

    def export(self):
        out = self.directory / "audit.jsonl"
        tmp = out.with_suffix(".tmp")
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file, self.connect() as db:
                for key, kind, status, body in db.execute("SELECT id,kind,status,body FROM entries ORDER BY seq"):
                    file.write(canonical({"id": key, "kind": kind, "status": status, **json.loads(body)}) + "\n")
            tmp.replace(out)
        finally:
            tmp.unlink(missing_ok=True)
