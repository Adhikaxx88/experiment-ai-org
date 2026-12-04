"""Start or remove a disposable T18 browser fixture on loopback port 24188."""

from io import BytesIO
import json
import os
import shutil
import subprocess
import sys
from uuid import uuid4
from zipfile import ZipFile

from check_fixture import HERE, PINS


def main(action):
    root = HERE / ".t18-browser"
    state = root / "project"
    if action == "up":
        root.mkdir()
        state.write_text(f"nusa-kb-t18-{uuid4().hex}", encoding="ascii")
    project = state.read_text(encoding="ascii")
    if not project.startswith("nusa-kb-t18-") or len(project) != len("nusa-kb-t18-") + 32:
        raise ValueError("Unexpected Compose project name")
    env = {key: value for key, value in os.environ.items() if not key.startswith("COMPOSE_")}
    env.update(T17_KB=str(HERE), T18_FRONTEND=str(HERE.parent / "frontend"),
               T18_ROUTES=str(HERE.parent / "backend" / "routes"),
               T18_BASE_COMPOSE=str(HERE / "fixture.compose.yaml"), COMPOSE_DISABLE_ENV_FILE="1")
    compose = ["docker", "compose", "-p", project, "--project-directory", str(root),
               "-f", str(HERE / "fixture.compose.yaml"), "-f", str(HERE / "web_fixture.compose.yaml")]

    def run(*args):
        print(subprocess.list2cmdline([*compose, *args]), flush=True)
        subprocess.run([*compose, *args], cwd=root, env=env, check=True)

    def down():
        run("down", "--volumes")
        for args in (("ps", "-aq"), ("network", "ls", "-q"), ("volume", "ls", "-q")):
            remaining = subprocess.check_output(
                ["docker", *args, "--filter", f"label=com.docker.compose.project={project}"]
            )
            assert not remaining.strip(), remaining
        assert root.resolve().parent == HERE
        shutil.rmtree(root)
        print(f"Cleanup verified for {project}; snapshot directory removed.")

    if action == "down":
        down()
        return

    configured = False
    try:
        for folder, revision in PINS.items():
            archive = subprocess.check_output(
                ["git", "archive", "--format=zip", revision, folder], cwd=HERE.parent
            )
            with ZipFile(BytesIO(archive)) as snapshot:
                snapshot.extractall(root)
        (root / "proxy.yaml").write_bytes((HERE / "proxy.yaml").read_bytes())
        run("config", "--services")
        configured = True
        run("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "150",
            "postgres", "fake", "proxy", "agent", "frontend")
        network, = json.loads(subprocess.check_output(
            ["docker", "network", "inspect", f"{project}_default"]
        ))
        assert network["Internal"]
        for container in network["Containers"]:
            service, = json.loads(subprocess.check_output(["docker", "inspect", container]))
            assert all(not mount["RW"] for mount in service["Mounts"] if mount["Type"] == "bind")
            attached = set(service["NetworkSettings"]["Networks"])
            ports = service["HostConfig"]["PortBindings"]
            if service["Config"]["Labels"]["com.docker.compose.service"] == "frontend":
                assert attached == {f"{project}_default", f"{project}_browser"}
                assert ports == {"8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": "24188"}]}, ports
            else:
                assert attached == {f"{project}_default"}
                assert not ports, ports
        print("Read-only mounts and internal network verified. Browser: http://127.0.0.1:24188/?fixture=t18")
    except Exception:
        if configured:
            down()
        raise


if __name__ == "__main__":
    if sys.argv[1:] not in (["up"], ["down"]):
        raise SystemExit("Usage: python -B kb/check_web_fixture.py up|down")
    main(sys.argv[1])
