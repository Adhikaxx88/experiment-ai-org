"""Restore a disposable procurement run, its evidence bytes and source revision."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import UUID, uuid4


def run(*cmd, env=None, cwd=None):
    return subprocess.check_output(cmd, env=env, cwd=cwd, text=True).strip()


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
        run("pg_dump","--format=custom","--no-owner","--file",str(backup),env=admin)
        run("createdb",db,env=admin)
        restored = dict(admin,PGDATABASE=db)
        run("pg_restore","--exit-on-error","--no-owner","--dbname",db,str(backup),env=restored)
        sql = lambda query: run("psql","-XAtq","-v","ON_ERROR_STOP=1","-c",query,env=restored)
        order = sql(f"SELECT o.item,o.color,o.quantity,o.amount_cents FROM public.broker_simulated_orders o JOIN public.broker_dispatch USING(action_id) WHERE run_id='{run_id}'")
        assert order == "chair|black|20|80000"
        assert sql(f"SELECT count(*) FROM public.receipts WHERE run_id='{run_id}'") == "1"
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
        print("Restored source tree, purchase, unique receipt and checksummed artifact to clean destinations")


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[2],Path(os.environ["NUSA_T24_BACKUP_INPUT"]))
