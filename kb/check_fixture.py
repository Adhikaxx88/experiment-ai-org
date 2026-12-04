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
    "orchestrator": "de114d35dedd5b562f8b04db8e58b63a981d5ac9",
    "gateway": "70d186167e2acfa7f3c777f09a0d71c4adba62b1",
    "executor": "88eabbad0eecd598bdd999e24e187e08d7e85f54",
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
