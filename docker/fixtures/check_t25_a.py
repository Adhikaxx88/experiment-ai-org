"""Verify D97 using the production volume definition and cached agent image.

T38-a should archive repositories from this Compose project's product_repos
named volume at NUSA_PROJECT_REPO_ROOT. Back up relative registry mappings
with the database and preserve Git refs, history and the agent UID/GID 65532.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent
ALTERNATE = "/var/lib/nusagent/alternate-repos"

GIT_PROBE = """
import json
import subprocess
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.models import Project
from backend.project_repos import project_repo_root, resolve_project_repo

root = project_repo_root()
mode = sys.argv[1]
projects = tuple(
    (UUID(int=i), name) for i, name in enumerate(("alpha", "beta"), start=1)
)

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

engine = create_engine("sqlite://")
Project.__table__.create(engine)
snapshot = {}
with Session(engine) as session:
    for project_id, name in projects:
        if mode == "seed":
            repo = root / name
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
            (repo / "result.txt").write_text(f"{name} calculator result\\n", encoding="utf-8")
            git(repo, "add", "result.txt")
            git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-qm", "Store fixture result")
            git(repo, "branch", "result")
            git(repo, "tag", "baseline")
        session.add(Project(id=project_id, name=name, repo_path=name))
        session.flush()
        repo = resolve_project_repo(session, project_id)
        snapshot[name] = {
            "refs": git(repo, "for-each-ref", "--format=%(refname) %(objectname)").splitlines(),
            "content": git(repo, "show", "refs/heads/result:result.txt"),
        }
        if mode == "bundle" and name == "alpha":
            git(repo, "bundle", "create", "/tmp/t25-alpha.bundle", "--all")
print(json.dumps({"root": str(root), "repos": snapshot}))
"""


def run(command, *, env=None, source=None, capture=False):
    print(subprocess.list2cmdline(command), flush=True)
    result = subprocess.run(
        command, cwd=ROOT, env=env, input=source, text=True, check=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else None


def main():
    project = f"nusa-t25a-{uuid4().hex[:12]}"
    compose = [
        "docker", "compose", "-p", project, "-f", "compose.yaml",
        "-f", "docker/fixtures/t25-a.compose.yaml",
    ]
    env = os.environ.copy()
    env.pop("COMPOSE_ENV_FILES", None)
    env.pop("NUSA_PROJECT_REPO_ROOT", None)
    env.update(
        COMPOSE_DISABLE_ENV_FILE="1",
        POSTGRES_PASSWORD="local-fixture",
        NUSA_POSTGRES_PASSWORD="local-fixture",
        LITELLM_MASTER_KEY="local-fixture",
        LITELLM_SALT_KEY="local-fixture",
        LANGSMITH_API_KEY="",
    )

    def dc(*args, source=None, capture=False):
        return run([*compose, *args], env=env, source=source, capture=capture)

    def snapshot(mode):
        output = dc("exec", "-T", "agent", "python", "-B", "-", mode, source=GIT_PROBE, capture=True)
        value = json.loads(output)
        print(output, flush=True)
        return value

    def container_id():
        value = dc("ps", "-q", "agent", capture=True)
        assert value, "Agent container not found"
        return value

    print(f"Compose project: {project}", flush=True)
    try:
        dc("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "30", "agent")
        dc("exec", "-T", "agent", "python", "-B", "-m", "unittest", "-v", "backend.test_project_repos")
        first_container = container_id()
        initial = snapshot("seed")
        assert initial["root"] == "/var/lib/nusagent/project-repos"
        assert set(initial["repos"]) == {"alpha", "beta"}
        for name, repo in initial["repos"].items():
            assert repo["content"] == f"{name} calculator result"
            assert {ref.split()[0] for ref in repo["refs"]} == {
                "refs/heads/main", "refs/heads/result", "refs/tags/baseline",
            }

        dc("stop", "agent")
        dc("start", "agent")
        assert container_id() == first_container and snapshot("read") == initial
        print("Stop/start: same container and identical repository refs/content", flush=True)

        env["NUSA_PROJECT_REPO_ROOT"] = ALTERNATE
        dc("up", "-d", "--no-deps", "--force-recreate", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "30", "agent")
        recreated = container_id()
        assert recreated != first_container
        assert snapshot("bundle") == {"root": ALTERNATE, "repos": initial["repos"]}
        print("Recreation: new container, alternate configured root, identical refs/content", flush=True)

        with tempfile.TemporaryDirectory(prefix="t25-a-export-", dir=FIXTURES) as scratch:
            bundle = Path(scratch) / "alpha.bundle"
            clone = Path(scratch) / "imported-alpha"
            dc("cp", "agent:/tmp/t25-alpha.bundle", str(bundle))
            exported = run(["git", "bundle", "list-heads", str(bundle)], capture=True)
            refs = dict(line.split()[::-1] for line in exported.splitlines())
            for ref in initial["repos"]["alpha"]["refs"]:
                name, sha = ref.split()
                assert refs[name] == sha
            run(["git", "clone", "-q", "--branch", "result", str(bundle), str(clone)])
            imported = run(["git", "-C", str(clone), "rev-parse", "HEAD"], capture=True)
            assert imported == refs["refs/heads/result"]
            assert (clone / "result.txt").read_text() == "alpha calculator result\n"
            print(f"Host bundle and clone verified: result={imported}", flush=True)
    finally:
        dc("down", "--volumes")
        for resource in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q")):
            assert not run([
                "docker", *resource, "--filter", f"label=com.docker.compose.project={project}",
            ], env=env, capture=True)
        print(f"Cleanup verified: {project} has no containers, networks or volumes", flush=True)


if __name__ == "__main__":
    main()
