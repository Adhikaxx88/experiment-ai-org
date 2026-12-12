"""Run T19 against reviewed dependency snapshots and cached local images."""

from argparse import ArgumentParser
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from orchestrator.check_coordinator import HERE


PINS = {
    "contracts": "0d11e3b", "gateway": "2acca083d65f1cfed265b4008b3dca990f315be1", "executor": "bd60f7d7afdabd61fc5632259aeef56838f683ba",
    "control": "b0d571b29d429a949b707582568771073169aaf1", "merge": "b9139046f5ce5ddfa68785df3899c7ae73c9611d", "kb": "7af169f6797aaef19a82eaee3158afa3d7ba717d",
}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--unit-only", action="store_true")
    parser.add_argument("--case", choices=("pass", "budget", "model-limit", "tool-limit", "user", "watchdog", "invalid-plan"))
    options = parser.parse_args()
    with TemporaryDirectory(prefix=".t19-", dir=HERE) as directory:
        snapshot = Path(directory)
        for path, revision in PINS.items():
            archive = subprocess.check_output(
                ["git", "archive", "--format=zip", revision, path], cwd=HERE.parent,
            )
            with ZipFile(BytesIO(archive)) as files:
                files.extractall(snapshot)
        if options.unit_only:
            sources = {**{path: snapshot / path for path in PINS}, "orchestrator": HERE, "worker": HERE.parent / "worker"}
            mounts = [arg for path, source in sources.items()
                      for arg in ("--mount", f"type=bind,source={source},target=/project/{path},readonly")]
            subprocess.run([
                "docker", "run", "--rm", "--pull", "never", "--network", "none", *mounts,
                "--workdir", "/project", "--entrypoint", "python",
                "nusa-foundation-t04-agent:latest",
                "-B", "-m", "unittest", "-v", "orchestrator.test_runtime", "orchestrator.test_runtime_dispatch",
            ], check=True)
        else:
            run_fixture(snapshot, options.case)


def run_fixture(snapshot, case):
    project = f"nusa-orchestrator-t19-{uuid4().hex}"
    env = {key: value for key, value in os.environ.items() if not key.startswith("COMPOSE_")}
    env.update(T14_ORCHESTRATOR=str(HERE), COMPOSE_DISABLE_ENV_FILE="1")
    env_file = snapshot / "compose.env"
    env_file.touch()
    compose = [
        "docker", "compose", "-p", project, "--project-directory", str(snapshot),
        "--env-file", str(env_file), "-f", str(HERE / "coordinator.compose.yaml"),
        "-f", str(HERE / "runtime.compose.yaml"),
    ]
    def run(*args):
        subprocess.run([*compose, *args], cwd=snapshot, env=env, check=True)

    try:
        run("up", "-d", "--pull", "never", "--no-build", "--wait", "--wait-timeout", "150")
        run("run", "--rm", "--no-deps", "--pull", "never", "probe", *(("--case", case) if case else ()))
    finally:
        run("down", "--volumes")
    for args in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q")):
        assert not subprocess.check_output(
            ["docker", *args, "--filter", f"label=com.docker.compose.project={project}"],
        ).strip()
    print(f"T19 Compose cleanup verified for {project}.")


if __name__ == "__main__":
    main()
