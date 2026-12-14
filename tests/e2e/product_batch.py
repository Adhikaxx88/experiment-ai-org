"""Run after TestProductQueueAdmission against the same disposable database."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import psycopg
from worker.release.product_batch import prepare


def verify():
    with psycopg.connect("") as db, tempfile.TemporaryDirectory() as folder:
        nonce, = db.execute("SELECT nonce FROM public.t07_test_cluster").fetchone()
        assert len(nonce) >= 24 and nonce == os.environ["NUSA_T10_TEST_NONCE"]
        tenant,project,run = db.execute(
            "SELECT tenant_id,project_id,run_id FROM public.product_merge_entries").fetchone()
        root = Path(folder)
        repo = root / str(tenant) / str(project)
        repo.parent.mkdir()
        subprocess.run(["git","init","-q","--bare",str(repo)],check=True)
        def git(*args,data=None):
            return subprocess.check_output(["git","--git-dir",str(repo),*args],input=data).decode().strip()
        tree = git("mktree",data=b"")
        base = git("-c","user.name=test","-c","user.email=test@example.invalid",
                   "commit-tree",tree,"-m","base")
        git("update-ref","refs/heads/simulated-target",base)
        conflict_blob = git("hash-object","-w","--stdin",data=b"existing owner content")
        subtree = git("mktree",data=f"100644 blob {conflict_blob}\tproduct.result.json\n".encode())
        conflicted_tree = git("mktree",data=f"040000 tree {subtree}\tartifacts\n".encode())
        conflicting = git("-c","user.name=test","-c","user.email=test@example.invalid",
                          "commit-tree",conflicted_tree,"-p",base,"-m","existing artifact")
        # Independent disposable starting ref for the conflict scenario.
        conflict_root = root / "conflict"
        conflict_repo = conflict_root / str(tenant) / str(project)
        conflict_repo.parent.mkdir(parents=True)
        subprocess.run(["git","clone","-q","--mirror",str(repo),str(conflict_repo)],check=True)
        # Transfer the reachable conflict commit without mutating the production target.
        git("update-ref","refs/nusa/fixture-conflict",conflicting)
        subprocess.run(["git","--git-dir",str(conflict_repo),"fetch","-q",str(repo),
                        "refs/nusa/fixture-conflict:refs/heads/simulated-target"],check=True)
        with db.transaction(force_rollback=True):
            assert prepare(db,conflict_root,tenant,project,run) == ("REJECTED",None)
            exclusions, = db.execute("SELECT exclusions FROM public.product_merge_batches WHERE run_id=%s",(run,)).fetchone()
            assert list(exclusions.values()) == ["destination_conflict"]
        verdict,tested = prepare(db,root,tenant,project,run)
        assert verdict == "VERIFIED" and tested != base
        assert git("rev-parse","refs/heads/simulated-target") == base
        assert "total_cents" in json.loads(git("show",tested+":artifacts/product.result.json"))
        db.commit()
        with psycopg.connect("") as restarted:
            assert prepare(restarted,root,tenant,project,run) == (verdict,tested)


if __name__ == "__main__":
    verify()
