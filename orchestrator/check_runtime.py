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
    "contracts": "0d11e3b", "gateway": "70d1861", "executor": "a33fa8a3a4230c468e1543e6d28b5f31bdbbbbea",
    "control": "cf2d854", "merge": "9f9958c", "kb": "199ac14",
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
            sources = {**{path: snapshot / path for path in PINS}, "orchestrator": HERE}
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
