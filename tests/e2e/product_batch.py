"""Run after TestProductQueueAdmission against the same disposable database."""
from hashlib import sha256
import secrets
import socket
import time
from urllib.error import HTTPError
from urllib.request import Request,urlopen
import json
import os
from pathlib import Path
import subprocess
import tempfile

import psycopg
from worker.release.product_backup import capture, restore
from worker.release.product_batch import prepare, promote


def decide(folder, project, run, decision):
    key = secrets.token_hex(32)
    grants = json.dumps([dict(project=str(project),actor="owner",role="approver",
                             sha256=sha256(key.encode()).hexdigest())])
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    binary = folder / "product-api"
    subprocess.run(["go","build","-buildvcs=false","-o",str(binary),"./cmd/api"],cwd="services",check=True)
    (folder/"evidence").mkdir(mode=0o700)
    env = dict(os.environ,PORT=str(port),NUSA_API_GRANTS=grants,NUSA_ARTIFACT_DIR=str(folder/"evidence"))
    proc = subprocess.Popen([binary,"loopback"],env=env)
    try:
        origin = f"http://127.0.0.1:{port}"
        for _ in range(80):
            try:
                with urlopen(origin+"/ready",timeout=1): break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("API readiness failed")
        with urlopen(Request(origin+"/api/v1/session",method="POST",
                             headers={"Authorization":"Bearer "+key}),timeout=5) as response:
            token = json.load(response)["token"]
        path = origin+f"/api/v1/runs/{run}/product-batch"
        headers = {"Authorization":"Bearer "+token}
        with urlopen(Request(path,headers=headers),timeout=5) as response:
            tag = response.headers["ETag"]
            assert json.load(response)["target"] == "refs/heads/simulated-target"
        def post(binding):
            req = Request(path,data=json.dumps({"decision":decision}).encode(),
                          headers={**headers,"If-Match":binding,"Content-Type":"application/json"})
            with urlopen(req,timeout=5) as response:
                return json.load(response)
        try:
            post('"wrong"')
        except HTTPError as err:
            assert err.code == 409
        else:
            raise AssertionError("changed binding accepted")
        assert post(tag)["decision"] == decision
        return tag.strip('"')
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def verify():
    with psycopg.connect("") as db, tempfile.TemporaryDirectory() as folder:
        nonce, = db.execute("SELECT nonce FROM public.t07_test_cluster").fetchone()
        assert len(nonce) >= 24 and nonce == os.environ["NUSA_T10_TEST_NONCE"]
        tenant,project,run = db.execute(
            """SELECT e.tenant_id,e.project_id,e.run_id FROM public.product_merge_entries e
               WHERE NOT EXISTS (SELECT FROM public.product_merge_batches b
                                 WHERE b.project_id=e.project_id AND b.run_id=e.run_id)
               ORDER BY e.run_id LIMIT 1""").fetchone()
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
            assert sorted(exclusions.values()) == ["destination_conflict","excluded_dependency"]
        # Validate two operator profiles on separately provisioned disposable repositories.
        for name,rule,field,limit in (("artifact-size","bytes-v1","",24),
                                      ("procurement","sum-v1","total_cents",79999)):
            scenario_root = root/name
            scenario_repo = scenario_root/str(tenant)/str(project)
            scenario_repo.parent.mkdir(parents=True)
            subprocess.run(["git","clone","-q","--bare",str(repo),str(scenario_repo)],check=True)
            with db.transaction(force_rollback=True):
                db.execute("INSERT INTO public.product_check_profiles VALUES(%s,%s,%s,%s,%s)",
                           (tenant,project,rule,field,limit))
                assert prepare(db,scenario_root,tenant,project,run) == ("REJECTED",None)
                details,excluded = db.execute("""SELECT check_evidence,exclusions
                    FROM public.product_merge_batches WHERE run_id=%s""",(run,)).fetchone()
                result = details["result"]
                assert not result["passed"] and len(result["attempts"])>=2
                if name == "artifact-size":
                    assert result["unresolved"] and not excluded
                else:
                    assert sorted(excluded.values()) == ["excluded_dependency","profile_violation"]
                assert subprocess.check_output(["git","--git-dir",str(scenario_repo),"rev-parse",
                    "refs/heads/simulated-target"],text=True).strip() == base
        verdict,tested = prepare(db,root,tenant,project,run)
        assert verdict == "VERIFIED" and tested != base
        assert git("rev-parse","refs/heads/simulated-target") == base
        assert "total_cents" in json.loads(git("show",tested+":artifacts/product.result.json"))
        db.commit()
        mode = os.environ.get("NUSA_BATCH_TEST","approved")
        decision = "DENIED" if mode == "denied" else "APPROVED"
        binding = decide(root,project,run,decision)
        with psycopg.connect("",autocommit=True) as restarted:
            assert prepare(restarted,root,tenant,project,run) == (verdict,tested)
            if mode == "profile":
                restarted.execute("INSERT INTO public.product_check_profiles VALUES(%s,%s,'bytes-v1','',2)",
                                  (tenant,project))
            if mode in ("denied","profile"):
                try:
                    promote(restarted,root,tenant,project,run)
                except PermissionError:
                    assert git("rev-parse","refs/heads/simulated-target") == base
                    return
                raise AssertionError("denied batch promoted")
            if mode == "stale":
                git("update-ref","refs/heads/simulated-target",conflicting,base)
                assert promote(restarted,root,tenant,project,run) == "STALE"
                assert git("rev-parse","refs/heads/simulated-target") == conflicting
                return
            assert promote(restarted,root,tenant,project,run) == "PROMOTED"
            assert git("rev-parse","refs/heads/simulated-target") == tested
            # Simulate loss of the DB acknowledgement after the atomic Git transaction.
            restarted.execute("UPDATE public.product_merge_promotions SET state='STARTED' WHERE binding=%s",(binding,))
            assert promote(restarted,root,tenant,project,run) == "PROMOTED"
            assert git("rev-parse","refs/nusa/promoted/"+binding) == tested
            backup = Path(os.environ.get("NUSA_T24_BACKUP_INPUT",root))/"product-backup"
            capture(restarted,repo,backup,tenant,project,run)
            refs = restore(restarted,backup,root/"recovered")
            assert refs["refs/heads/simulated-target"] == tested
            manifest = backup/"manifest.json"
            original = manifest.read_bytes()
            corrupt = json.loads(original)
            corrupt["refs"]["refs/heads/simulated-target"] = base
            try:
                manifest.write_text(json.dumps(corrupt))
                try:
                    restore(restarted,backup,root/"unexpected")
                except ValueError:
                    assert not (root/"unexpected").exists()
                else:
                    raise AssertionError("changed ref manifest accepted")
            finally:
                manifest.write_bytes(original)


if __name__ == "__main__":
    verify()
