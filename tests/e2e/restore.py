"""Restore a disposable procurement run, its evidence bytes and source revision."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
from contextlib import closing
import secrets
import socket
import time
from urllib.request import Request, urlopen
import subprocess
import tempfile
from uuid import UUID, uuid4


def run(*cmd, env=None, cwd=None):
    return subprocess.check_output(cmd, env=env, cwd=cwd, text=True).strip()


def rollback(folder, db, project, run_id, artifact, data):
    revision = os.environ["NUSA_T24_ROLLBACK_SHA"]
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("invalid rollback revision")
    fresh = folder/"fresh"
    run("git","merge-base","--is-ancestor",revision,"HEAD",cwd=fresh)
    run("git","checkout","--quiet","--detach",revision,cwd=fresh)
    binary = folder/"prior-api"
    run("go","build","-o",str(binary),"./cmd/api",cwd=fresh/"services")
    key = secrets.token_hex(32)
    grant = dict(project=project, actor="owner", role="owner", sha256=hashlib.sha256(key.encode()).hexdigest())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    env = dict(os.environ,PGDATABASE=db,NUSA_ARTIFACT_DIR=str(folder/"restored-artifacts"),
               NUSA_API_GRANTS=json.dumps([grant]),PORT=str(port))
    origin = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([binary,"loopback"],cwd=fresh,env=env)
    try:
        for _ in range(150):
            try:
                with urlopen(origin+"/ready",timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("previous revision failed readiness on restored state")
        with urlopen(Request(origin+"/api/v1/session",method="POST",headers={"Authorization":"Bearer "+key}),timeout=5) as response:
            token = json.load(response)["token"]
        path = f"/api/v1/runs/{run_id}/artifacts/{artifact}"
        with urlopen(Request(origin+path,headers={"Authorization":"Bearer "+token}),timeout=5) as response:
            assert json.load(response) == json.loads(data)
    finally:
        proc.terminate()
        proc.wait(timeout=8)


def verify(root, captured):
    assert os.environ["PGHOST"] == "127.0.0.1" and os.environ["PGDATABASE"] == "nusa"
    assert run("psql","-XAtqc","SELECT nonce FROM public.t07_test_cluster") == os.environ["NUSA_T10_TEST_NONCE"]
    run_id = str(UUID((captured/"run-id").read_text()))
    db = "nusa_drill_"+uuid4().hex
    admin = dict(os.environ,PGUSER=os.environ["POSTGRES_ADMIN_USER"],PGPASSWORD=os.environ["POSTGRES_ADMIN_PASSWORD"])
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        archive = folder/"source.bundle"
        run("git","bundle","create",str(archive),"HEAD",cwd=root)
        run("git","clone","-q",str(archive),str(folder/"fresh"))
        assert run("git","rev-parse","HEAD^{tree}",cwd=folder/"fresh") == run("git","rev-parse","HEAD^{tree}",cwd=root)
        backup = folder/"database.dump"
        service = os.environ.get("NUSA_T24_PG_CONTAINER")
        if service:
            if len(service) != 64 or any(c not in "0123456789abcdef" for c in service):
                raise ValueError("invalid disposable CI database container")
            with backup.open("wb") as stream:
                subprocess.run(["docker","exec",service,"pg_dump","-U","postgres","-d","nusa","-Fc"],
                               stdout=stream,check=True)
        else:
            run("pg_dump","--format=custom","--file",str(backup),env=admin)
        run("createdb",db,env=admin)
        restored = dict(admin,PGDATABASE=db)
        if service:
            with backup.open("rb") as stream:
                subprocess.run(["docker","exec","-i",service,"pg_restore","-U","postgres",
                                "--exit-on-error","--dbname",db],stdin=stream,check=True)
        else:
            run("pg_restore","--exit-on-error","--dbname",db,str(backup),env=restored)
        sql = lambda query: run("psql","-XAtq","-v","ON_ERROR_STOP=1","-c",query,env=restored)
        order = sql(f"SELECT o.item,o.color,o.quantity,o.amount_cents FROM public.broker_simulated_orders o JOIN public.broker_dispatch USING(action_id) WHERE run_id='{run_id}'")
        assert order == "chair|black|20|80000"
        assert sql(f"SELECT count(*) FROM public.receipts WHERE run_id='{run_id}'") == "1"
        import psycopg
        from worker.release.product_backup import restore as restore_product
        with psycopg.connect(dbname=db) as recovered_db:
            restore_product(recovered_db,captured/"product-backup",folder/"restored-product")
        restored_checkpoint = folder / "restored-scheduler.sqlite"
        source_checkpoint = captured / "scheduler.sqlite"
        if not source_checkpoint.is_file():
            raise RuntimeError("missing captured scheduler checkpoint")
        shutil.copy2(source_checkpoint,restored_checkpoint)
        with closing(sqlite3.connect(restored_checkpoint.as_uri()+"?mode=ro",uri=True)) as checkpoint:
            assert checkpoint.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            jobs = checkpoint.execute("SELECT id,state,receipt FROM jobs WHERE run=?",(run_id,)).fetchall()
            task,receipt = sql(f"SELECT q.task_id,r.receipt_ref FROM public.action_requests q JOIN public.receipts r ON r.action_id=q.id WHERE q.run_id='{run_id}'").split("|")
            assert jobs == [(task,"SUCCEEDED",receipt)]
            holds = checkpoint.execute("SELECT action FROM broker_holds WHERE run=? AND task=?",(run_id,task)).fetchall()
            assert holds == [(sql(f"SELECT action_id FROM public.receipts WHERE run_id='{run_id}'"),)]
        artifact, digest = sql(f"SELECT artifact_id,encode(checksum,'hex') FROM public.evidence_refs WHERE run_id='{run_id}'").split("|")
        artifact = str(UUID(artifact))
        stored = folder/"backup-artifacts"
        restored_artifacts = folder/"restored-artifacts"
        stored.mkdir(mode=0o700)
        shutil.copy2(captured/artifact,stored/artifact)
        shutil.copytree(stored,restored_artifacts)
        data = (restored_artifacts/artifact).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest
        state = json.loads(data)
        assert (state["quantity"],state["amount_cents"],state["status"]) == (20,80000,"VERIFIED")
        project = str(UUID(sql(f"SELECT project_id FROM public.cases WHERE run_id='{run_id}'")))
        rollback(folder,db,project,run_id,artifact,data)
        print("Previous API served the restored artifact after rollback")
        print("Restored source tree, purchase, unique receipt and checksummed artifact to clean destinations")


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[2],Path(os.environ["NUSA_T24_BACKUP_INPUT"]))
