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
        tested = None
        verdict = "REJECTED" if rejected else "VERIFIED"
        if not rejected:
            tree = git("write-tree").decode().strip()
            for m in members:
                actual = git("cat-file","blob",tree+":artifacts/"+m["destination"]+".json")
                if sha256(actual).hexdigest() != m["sha256"]:
                    raise ValueError("combined artifact verification failed")
                json.loads(actual)
            tested = git("-c","user.name=Nusa","-c","user.email=batch@example.invalid",
                         "commit-tree",tree,"-p",base,"-m","Verified batch "+str(run)).decode().strip()
            # Each immutable ref is content-addressed. A retry after a DB rollback
            # may leave an unused object but can never replace a tested batch.
            git("update-ref","refs/nusa/tested/"+tested,tested)
        connection.execute("""INSERT INTO public.product_merge_batches
            (tenant_id,project_id,run_id,base_sha,tested_sha,members,verdict,exclusions)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
            (tenant,project,run,base,tested,Jsonb(members),verdict,Jsonb(rejected)))
        return verdict,tested


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("tenant","project","run"):
        parser.add_argument(field,type=UUID)
    scope = parser.parse_args()
    with psycopg.connect("") as connection:
        print(prepare(connection,Path(os.environ["NUSA_PRODUCT_REPOSITORIES"]),
                      scope.tenant,scope.project,scope.run))


if __name__ == "__main__":
    main()
