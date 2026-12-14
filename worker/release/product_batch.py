"""Prepare one verified product batch from the Broker's durable release queue."""
import argparse
from graphlib import TopologicalSorter
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import sys
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb


def prepare(connection, root: Path, tenant: UUID, project: UUID, run: UUID):
    repository = root.resolve() / str(tenant) / str(project)
    if repository.resolve() != repository or not repository.is_dir():
        raise ValueError("unprovisioned product repository")
    with tempfile.TemporaryDirectory() as folder, connection.transaction():
        env = {"PATH": os.defpath, "HOME": folder, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_INDEX_FILE": str(Path(folder) / "index"), "GIT_NO_REPLACE_OBJECTS": "1"}
        def git(*args, data=None):
            return subprocess.check_output(
                ["git", "-c", "core.hooksPath=/dev/null", "--git-dir", str(repository), *args],
                input=data, env=env, timeout=20)
        if git("rev-parse", "--is-bare-repository").strip() != b"true":
            raise ValueError("product repository must be bare")
        connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (str(project),))
        existing = connection.execute(
            "SELECT verdict,tested_sha FROM public.product_merge_batches WHERE tenant_id=%s AND project_id=%s AND run_id=%s",
            (tenant,project,run)).fetchone()
        if existing:
            return existing
        rows = connection.execute("""
            SELECT e.task_id,e.release_id,e.dependencies,r.destination,r.content,r.sha256
            FROM public.product_merge_entries e JOIN public.quality_releases r ON r.action_id=e.release_id
            JOIN public.quality_verdicts v ON v.action_id=r.verification
            JOIN public.receipts rc ON rc.action_id=e.release_id
            JOIN public.broker_dispatch d ON d.action_id=e.release_id
            WHERE e.tenant_id=%s AND e.project_id=%s AND e.run_id=%s AND d.state='COMPLETED'
            AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id IN(e.release_id,v.candidate,v.action_id))
            ORDER BY e.task_id LIMIT 129""", (tenant,project,run)).fetchall()
        if not 1 <= len(rows) <= 128:
            raise ValueError("batch requires 1 to 128 receipted releases")
        base = git("rev-parse","--verify","refs/heads/simulated-target^{commit}").decode().strip()
        git("read-tree",base)
        by_task = {row[0]: row for row in rows}
        rejected = {}
        members = []
        for task in TopologicalSorter({row[0]:row[2] for row in rows}).static_order():
            if task not in by_task:
                rejected[str(task)] = "missing_dependency"
                continue
            _, release, deps, dest, content, digest = by_task[task]
            members.append({"task":str(task),"release":str(release),"dependencies":list(map(str,deps)),
                            "destination":dest,"sha256":digest})
            if any(str(dep) in rejected for dep in deps):
                rejected[str(task)] = "excluded_dependency"
                continue
            if sha256(content.encode()).hexdigest() != digest:
                rejected[str(task)] = "artifact_digest"
                continue
            if not re.fullmatch(r"product\.[a-z0-9_.-]{1,54}", dest):
                raise ValueError("invalid destination")
            path = "artifacts/" + dest + ".json"
            blob = git("hash-object","-w","--stdin",data=content.encode()).decode().strip()
            prior = git("ls-files","--stage","--",path)
            if prior and prior.split()[1].decode() != blob:
                rejected[str(task)] = "destination_conflict"
                continue
            git("update-index","--add","--cacheinfo","100644",blob,path)
        profile_row = connection.execute("""SELECT rule,field,ceiling FROM public.product_check_profiles
            WHERE tenant_id=%s AND project_id=%s FOR SHARE""",(tenant,project)).fetchone()
        rule,field,limit = profile_row or ("bytes-v1","",1048576)
        profile = {"rule":rule,"field":field,"limit":limit}
        checker = Path(__file__).with_name("batch_check.py").resolve()
        evidence = {"profile":profile,"checker_sha256":sha256(checker.read_bytes()).hexdigest()}
        tested = None
        verdict = "REJECTED" if rejected else "VERIFIED"
        if not rejected:
            tree = git("write-tree").decode().strip()
            inputs = []
            for m in members:
                actual = git("cat-file","blob",tree+":artifacts/"+m["destination"]+".json")
                if sha256(actual).hexdigest() != m["sha256"]:
                    raise ValueError("combined artifact verification failed")
                inputs.append({**m,"content":actual.decode()})
            checked = subprocess.run([sys.executable,"-I","-S","-B",str(checker)],
                input=json.dumps({"profile":profile,"rows":inputs}).encode(),capture_output=True,
                cwd=folder,env={"PATH":os.defpath},timeout=6,check=True)
            evidence["result"] = json.loads(checked.stdout)
            if not evidence["result"]["passed"]:
                verdict = "REJECTED"
                rejected.update(evidence["result"]["excluded"])
        if verdict == "VERIFIED":
            tested = git("-c","user.name=Nusa","-c","user.email=batch@example.invalid",
                         "commit-tree",tree,"-p",base,"-m","Verified batch "+str(run)).decode().strip()
            # Each immutable ref is content-addressed. A retry after a DB rollback
            # may leave an unused object but can never replace a tested batch.
            git("update-ref","refs/nusa/tested/"+tested,tested)
        connection.execute("""INSERT INTO public.product_merge_batches
            (tenant_id,project_id,run_id,base_sha,tested_sha,members,verdict,exclusions,check_evidence)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (tenant,project,run,base,tested,Jsonb(members),verdict,Jsonb(rejected),Jsonb(evidence)))
        return verdict,tested


def promote(connection, root: Path, tenant: UUID, project: UUID, run: UUID):
    """Commit intent before the CAS. An interrupted intent permits only read-back."""
    if not connection.autocommit:
        raise ValueError("promotion requires independent committed transactions")
    repo = root.resolve() / str(tenant) / str(project)
    if repo.resolve() != repo or not repo.is_dir():
        raise ValueError("unprovisioned repository")
    target = "refs/heads/simulated-target"
    scope = (tenant, project, run)
    def git(*args, data=None):
        return subprocess.run(["git","-c","core.hooksPath=/dev/null","--git-dir",str(repo),*args],
                              input=data, capture_output=True, timeout=10,
                              env={"PATH":os.defpath,"GIT_NO_REPLACE_OBJECTS":"1",
                                   "GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null"})
    if git("rev-parse","--is-bare-repository").stdout.strip() != b"true":
        raise ValueError("expected a bare product repository")
    def authorize():
        connection.execute("LOCK TABLE public.broker_revocations IN SHARE MODE")
        row = connection.execute("""
            SELECT b.base_sha,b.tested_sha,b.binding,b.check_evidence
            FROM public.product_merge_bindings b JOIN public.product_merge_decisions d
              USING(project_id,run_id,binding)
            JOIN public.iam_humans h ON h.project_id=b.project_id AND h.actor=d.actor
            JOIN public.identities i ON i.project_id=h.project_id AND i.actor=h.actor
            WHERE b.tenant_id=%s AND b.project_id=%s AND b.run_id=%s
              AND d.decision='APPROVED' AND d.expires_at>clock_timestamp()
              AND h.role='approver' AND h.active AND i.active
              AND NOT EXISTS(SELECT FROM jsonb_array_elements(b.members) AS m
                JOIN public.quality_releases r ON r.action_id=(m->>'release')::uuid
                JOIN public.quality_verdicts v ON v.action_id=r.verification
                JOIN public.broker_revocations revoked ON revoked.action_id IN(r.action_id,v.action_id,v.candidate))
            FOR SHARE OF d,h,i""",scope).fetchone()
        if not row:
            raise PermissionError("active approval for this exact verified batch is required")
        connection.execute("LOCK TABLE public.product_check_profiles IN SHARE MODE")
        current = connection.execute("""SELECT rule,field,ceiling FROM public.product_check_profiles
            WHERE tenant_id=%s AND project_id=%s FOR SHARE""",(tenant,project)).fetchone()
        rule,field,limit = current or ("bytes-v1","",1048576)
        evidence = row[3]
        if (evidence["profile"] != {"rule":rule,"field":field,"limit":limit}
                or evidence["checker_sha256"] != sha256(Path(__file__).with_name("batch_check.py").read_bytes()).hexdigest()
                or evidence.get("result",{}).get("passed") is not True):
            raise PermissionError("verified check profile changed")
        return row[:3]

    with connection.transaction():
        base,tested,binding = authorize()
        created = connection.execute("""INSERT INTO public.product_merge_promotions
            (project_id,run_id,binding,state) VALUES(%s,%s,%s,'STARTED')
            ON CONFLICT DO NOTHING RETURNING state""",(project,run,binding)).fetchone()
    with connection.transaction():
        state,prior = connection.execute("""SELECT state,binding FROM public.product_merge_promotions
            WHERE project_id=%s AND run_id=%s FOR UPDATE""",(project,run)).fetchone()
        if prior != binding:
            raise PermissionError("changed promotion binding")
        if state != "STARTED":
            return state
        if authorize() != (base,tested,binding):
            raise PermissionError("changed batch")
        marker = "refs/nusa/promoted/"+binding
        seen = git("rev-parse","--verify",marker)
        current = git("rev-parse","--verify",target).stdout.strip().decode()
        if seen.returncode == 0 and seen.stdout.strip().decode() == tested and current == tested:
            state = "PROMOTED"
        elif not created or seen.returncode == 0:
            state = "NEEDS_REVIEW"
        elif current != base:
            state = "STALE"
        elif git("merge-base","--is-ancestor",base,tested).returncode != 0:
            state = "NEEDS_REVIEW"
        else:
            commands = f"start\nupdate {target} {tested} {base}\ncreate {marker} {tested}\nprepare\ncommit\n"
            state = "PROMOTED" if git("update-ref","--stdin",data=commands.encode()).returncode == 0 else "NEEDS_REVIEW"
        connection.execute("""UPDATE public.product_merge_promotions SET state=%s
            WHERE project_id=%s AND run_id=%s""",(state,project,run))
        return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("tenant","project","run"):
        parser.add_argument(field,type=UUID)
    parser.add_argument("--promote",action="store_true")
    scope = parser.parse_args()
    with psycopg.connect("",autocommit=True) as connection:
        operation = promote if scope.promote else prepare
        print(operation(connection,Path(os.environ["NUSA_PRODUCT_REPOSITORIES"]),
                      scope.tenant,scope.project,scope.run))


if __name__ == "__main__":
    main()
