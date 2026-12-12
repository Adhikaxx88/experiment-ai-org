"""Run T14 with cached images and read-only pinned fixture inputs."""

from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
PINS = {"contracts": "0d11e3b", "gateway": "2acca083d65f1cfed265b4008b3dca990f315be1", "executor": "f1b9fdef53dea33a8281c529e111e638e52b8253"}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--unit-only", action="store_true", help="Run tests without Compose services")
    options = parser.parse_args()
    project = f"nusa-orchestrator-t14-{uuid4().hex}"
    env = {key: value for key, value in os.environ.items() if not key.startswith("COMPOSE_")}
    env["T14_ORCHESTRATOR"] = str(HERE)
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"
    with TemporaryDirectory(dir=HERE, prefix=".t14-") as directory:
        root = Path(directory)
        for path, revision in PINS.items():
            archive = subprocess.check_output(
                ["git", "archive", "--format=zip", revision, path], cwd=HERE.parent,
            )
            with ZipFile(BytesIO(archive)) as snapshot:
                snapshot.extractall(root)
        if options.unit_only:
            sources = {**{path: root / path for path in PINS}, "orchestrator": HERE, "worker": HERE.parent / "worker"}
            mounts = [arg for path, source in sources.items()
                      for arg in ("--mount", f"type=bind,source={source},target=/project/{path},readonly")]
            subprocess.run([
                "docker", "run", "--rm", "--pull", "never", "--network", "none",
                *mounts,
                "--workdir", "/project", "--entrypoint", "python",
                "nusa-foundation-t04-agent:latest",
                "-B", "-m", "unittest", "-v", "orchestrator.test_coordinator",
            ], check=True)
            return
        env_file = root / "compose.env"
        env_file.touch()
        compose = ["docker", "compose", "-p", project, "--project-directory", directory,
                   "--env-file", str(env_file), "-f", str(HERE / "coordinator.compose.yaml")]

        def run(*args):
            subprocess.run([*compose, *args], cwd=root, env=env, check=True)

        try:
            run("up", "-d", "--pull", "never", "--no-build", "--wait", "--wait-timeout", "150")
            network = json.loads(subprocess.check_output(
                ["docker", "network", "inspect", f"{project}_default"], text=True,
            ))[0]
            if not network["Internal"]:
                raise AssertionError("T14 requires an internal Compose network")
            for container in network["Containers"]:
                service = json.loads(subprocess.check_output(
                    ["docker", "inspect", container], text=True,
                ))[0]
                if service["HostConfig"]["PortBindings"] or any(
                    mount["Type"] == "bind" and mount["RW"] for mount in service["Mounts"]
                ):
                    raise AssertionError("T14 requires read-only binds and no published ports")
            run("run", "--rm", "--no-deps", "--pull", "never", "--entrypoint", "python",
                "probe", "-B", "-m", "unittest", "-v", "orchestrator.test_coordinator")
            run("run", "--rm", "--no-deps", "--pull", "never", "probe")
        finally:
            run("down", "--volumes")

    for args in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q")):
        remaining = subprocess.check_output(
            ["docker", *args, "--filter", f"label=com.docker.compose.project={project}"],
            text=True,
        )
        if remaining.strip():
            raise RuntimeError(f"Fixture Docker resources remain for {project}")
    print(f"Cleanup verified for {project}; snapshot directory removed.")


if __name__ == "__main__":
    main()
