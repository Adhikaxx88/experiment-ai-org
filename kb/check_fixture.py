"""Launch T17-a in its own internal Compose project using cached images."""

from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
PINS = {
    "contracts": "0d11e3b93eed725bd6ca70b21d64a0f0a2a58274",
    "orchestrator": "ca5e4cde0c17138d98c10e89b43be933c4b98b24",
    "gateway": "2acca083d65f1cfed265b4008b3dca990f315be1",
    "executor": "6cf4e046ca7c2177d0276a4d372bd960009d622b",
}


def main():
    project = f"nusa-kb-t17a-{uuid4().hex}"
    env = {key: value for key, value in os.environ.items() if not key.startswith("COMPOSE_")}
    env.update(T17_KB=str(HERE), COMPOSE_DISABLE_ENV_FILE="1")
    with TemporaryDirectory(dir=HERE, prefix=".t17a-") as directory:
        root = Path(directory)
        for folder, revision in PINS.items():
            archive = subprocess.check_output(
                ["git", "archive", "--format=zip", revision, folder], cwd=HERE.parent
            )
            with ZipFile(BytesIO(archive)) as snapshot:
                snapshot.extractall(root)
        (root / "proxy.yaml").write_bytes((HERE / "proxy.yaml").read_bytes())
        compose = ["docker", "compose", "-p", project, "--project-directory", directory,
                   "-f", str(HERE / "fixture.compose.yaml")]

        def run(*args):
            print(subprocess.list2cmdline([*compose, *args]), flush=True)
            subprocess.run([*compose, *args], cwd=root, env=env, check=True)

        try:
            run("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "150")
            network, = json.loads(subprocess.check_output(
                ["docker", "network", "inspect", f"{project}_default"]
            ))
            assert network["Internal"]
            for container in network["Containers"]:
                service, = json.loads(subprocess.check_output(["docker", "inspect", container]))
                assert not service["HostConfig"]["PortBindings"]
                assert all(not mount["RW"] for mount in service["Mounts"] if mount["Type"] == "bind")
            print("Verified internal network, no host port bindings, read-only bind mounts.", flush=True)
            run("run", "--rm", "--no-deps", "--pull", "never", "probe")
        finally:
            run("down", "--volumes")

    for args in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q")):
        remaining = subprocess.check_output(
            ["docker", *args, "--filter", f"label=com.docker.compose.project={project}"]
        )
        assert not remaining.strip(), remaining
    print(f"Cleanup verified for {project}; snapshot directory removed.")


if __name__ == "__main__":
    main()
