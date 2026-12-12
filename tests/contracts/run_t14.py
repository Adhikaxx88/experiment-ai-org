"""Extract reviewed Git objects and run local T14 probes from Reviewer worktree."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
PINS = {
    "contracts": "0d11e3b93eed725bd6ca70b21d64a0f0a2a58274",
    "budget": "eac97ea10e10a1feecf4cfbe5777e6b208cbb12b",
    "gateway": "7ac321e36095944b0adc10b852cbf4387e93cef4",
    "planner": "9f7695f28250b26e717e0a42f441b38962dd267e",
    "orchestrator": "194ac11280ab8807c958b9abd15547c4b8039bc2",
    "runner": "df64a470aeae63e46708256933c9f9defa190aaf",
    "executor": "70dfdd65ea63c16f397828530916d7ca545f61b6",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def snapshot(root, directory, revision, dest):
    files = git("ls-tree", "-r", "--name-only", revision, directory).decode().splitlines()
    assert files
    for path in files:
        target = root / dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(git("show", f"{revision}:{path}"))


def check_inputs():
    if git("branch", "--show-current").strip() == b"main":
        raise RuntimeError("Run the review probe on a temporary branch")
    for label, pin in PINS.items():
        assert git("rev-parse", f"{pin}^{{commit}}").decode().strip() == pin
        print(label, pin, flush=True)
    assert git("show", f"{PINS['budget']}:gateway/budget.py") == git("show", f"{PINS['gateway']}:gateway/budget.py")
    assert git("show", f"{PINS['planner']}:orchestrator/fixture.py") == git("show", f"{PINS['orchestrator']}:orchestrator/fixture.py")
    assert git("show", f"{PINS['runner']}:executor/runner.py") == git("show", f"{PINS['executor']}:executor/runner.py")


def run_connected(root, env, runner=False):
    snapshot(root, "contracts", PINS["contracts"], "foundation")
    snapshot(root, "gateway", PINS["gateway"], "gateway")
    snapshot(root, "orchestrator", PINS["orchestrator"], ".")
    snapshot(root, "executor", PINS["runner" if runner else "executor"], "work")
    overlay = root / "work" / "t14.compose.yaml"
    overlay.write_text("""services:
  probe:
    entrypoint: ["python", "-B", "-u", "/review/t14_contract.py"]
    environment:
      PYTHONPATH: /project
      DATABASE_URL: postgresql://fixture:fixture@postgres:5432/fixture
    volumes:
      - ../../orchestrator:/project/orchestrator:ro
      - ../../t14_contract.py:/review/t14_contract.py:ro
""", encoding="utf-8")
    (root / "t14_contract.py").write_bytes(Path(__file__).with_name("t14_contract.py").read_bytes())
    project = "nusa-review-t14-" + uuid4().hex[:10]
    args = ["docker", "compose", "-p", project, "-f", "executor/fixture.compose.yaml",
            *([] if runner else ["-f", "executor/quality.compose.yaml", "-f", "t14.compose.yaml"])]

    def compose(*args_tail, capture=False):
        command = args + list(args_tail)
        print(" ".join(command), flush=True)
        return subprocess.run(command, cwd=overlay.parent, env=env, check=True,
                              text=True, capture_output=capture).stdout

    config = json.loads(compose("config", "--format", "json", capture=True))
    assert config["networks"]["default"]["internal"]
    assert all(not service.get("ports") and service["pull_policy"] == "never"
               for service in config["services"].values())
    probe_mounts = {m["target"]: m for m in config["services"]["probe"]["volumes"]}
    for mount in (("/project/contracts",) if runner else ("/project/contracts", "/project/orchestrator", "/project/gateway", "/review/t14_contract.py")):
        assert probe_mounts[mount]["read_only"]
    try:
        compose("up", "-d", "--pull", "never", "--no-build", "--wait", "--wait-timeout", "150", *(("proxy", "fake") if runner else ("postgres", "proxy", "fake")))
        assert subprocess.check_output(["docker", "network", "inspect", project + "_default",
                                        "--format", "{{.Internal}}"]).strip() == b"true"
        compose("run", "--rm", "--no-deps", "-T", "probe")
    finally:
        compose("down", "--volumes", "--remove-orphans")
        for command in (["ps", "-a"], ["network", "ls"], ["volume", "ls"]):
            assert not subprocess.check_output(["docker", *command, "--filter",
                                                 f"label=com.docker.compose.project={project}", "-q"]).strip()
        assert not any((root / "work" / "executor").glob("*-fixture-*"))
        print("T14 connected project and fixture cleanup verified", flush=True)


def run_budget(root, env):
    snapshot(root, "gateway", PINS["budget"], ".")
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = git(
        "rev-parse", "--path-format=absolute", "--git-path", "objects"
    ).decode().strip()
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "gateway/check-budget.ps1"]
    print(" ".join(command), flush=True)
    subprocess.run(command, cwd=root, env=env, check=True)
    assert not list((root / "gateway").glob(".t08-*"))
    print("Pinned T08 budget regression exit=0; script teardown passed", flush=True)


if __name__ == "__main__":
    check_inputs()
    main_before = git("rev-parse", "HEAD")
    environment = os.environ.copy()
    environment.pop("COMPOSE_ENV_FILES", None)
    environment["COMPOSE_DISABLE_ENV_FILE"] = "1"
    with TemporaryDirectory(prefix="t14-review-", dir=Path(__file__).resolve().parent) as scratch:
        if sys.argv[1] == "runner":
            run_connected(Path(scratch), environment, runner=True)
        else:
            {"connected": run_connected, "budget": run_budget}[sys.argv[1]](Path(scratch), environment)
    assert git("rev-parse", "HEAD") == main_before
    print("Disposable snapshot removed; project main unchanged", flush=True)
