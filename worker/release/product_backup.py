"""Capture or restore a promoted disposable product repository against PostgreSQL."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import tempfile
from uuid import UUID


def _git(repo, *args):
    return subprocess.check_output(["git","--git-dir",str(repo),"-c","core.hooksPath=/dev/null",*args],
        env={"PATH":os.defpath,"GIT_CONFIG_GLOBAL":"/dev/null","GIT_CONFIG_NOSYSTEM":"1",
             "GIT_NO_REPLACE_OBJECTS":"1"},text=True,timeout=45).strip()


def _refs(connection, tenant, project, run):
    row = connection.execute("""SELECT b.tested_sha,b.binding FROM public.product_merge_bindings b
        JOIN public.product_merge_promotions p USING(project_id,run_id,binding)
        WHERE b.tenant_id=%s AND b.project_id=%s AND b.run_id=%s AND p.state='PROMOTED'""",
        (tenant,project,run)).fetchone()
    if not row:
        raise ValueError("no confirmed promotion for recovery")
    tested,binding = row
    return {name:tested for name in ("refs/heads/simulated-target","refs/nusa/tested/"+tested,
                                      "refs/nusa/promoted/"+binding)}


def _digest(path):
    with path.open("rb") as source:
        return file_digest(source,"sha256").hexdigest()


def capture(connection, repo, backup, tenant, project, run):
    refs = _refs(connection,tenant,project,run)
    backup.mkdir(mode=0o700)
    bundle = backup/"product.bundle"
    _git(repo,"bundle","create",str(bundle),*refs)
    actual = {name:sha for sha,name in (line.split() for line in _git(repo,"bundle","list-heads",str(bundle)).splitlines())}
    if actual != refs:
        raise ValueError("captured refs disagree with the database")
    manifest = dict(tenant=str(tenant),project=str(project),run=str(run),refs=refs,sha256=_digest(bundle))
    (backup/"manifest.json").write_text(json.dumps(manifest,sort_keys=True))


def restore(connection, backup, destination):
    manifest = json.loads((backup/"manifest.json").read_text())
    tenant,project,run = (UUID(manifest[key]) for key in ("tenant","project","run"))
    refs = _refs(connection,tenant,project,run)
    bundle = backup/"product.bundle"
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if manifest["refs"] != refs or _digest(bundle) != manifest["sha256"]:
        raise ValueError("database or bundle disagrees with recovery manifest")
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        repo = Path(folder)/"product.git"
        subprocess.run(["git","init","--bare","-q",str(repo)],check=True)
        _git(repo,"bundle","verify",str(bundle))
        _git(repo,"fetch","--no-tags",str(bundle),*(name+":"+name for name in refs))
        actual = {name:sha for name,sha in (line.split() for line in _git(repo,"for-each-ref","--format=%(refname) %(objectname)").splitlines())}
        if actual != refs:
            raise ValueError("restored product refs disagree with promoted SHA")
        _git(repo,"fsck","--full","--no-dangling")
        # Publish only to a newly reserved destination, never over an existing repo.
        destination.mkdir(mode=0o700)
        repo.rename(destination/"product.git")
    return refs


def main():
    import argparse
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation",required=True)
    save = commands.add_parser("capture")
    save.add_argument("root",type=Path)
    save.add_argument("backup",type=Path)
    for field in ("tenant","project","run"):
        save.add_argument(field,type=UUID)
    load = commands.add_parser("restore")
    load.add_argument("backup",type=Path)
    load.add_argument("destination",type=Path)
    args = parser.parse_args()
    with psycopg.connect("") as connection:
        if args.operation == "capture":
            repo = args.root.resolve()/str(args.tenant)/str(args.project)
            if not repo.is_dir() or repo.resolve() != repo:
                raise ValueError("unprovisioned product repository")
            capture(connection,repo,args.backup.resolve(),args.tenant,args.project,args.run)
        else:
            restore(connection,args.backup.resolve(),args.destination)


if __name__ == "__main__":
    main()
