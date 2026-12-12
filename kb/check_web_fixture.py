"""Start or remove a disposable T18 or T19 browser fixture."""

from io import BytesIO
import json
import os
import shutil
import subprocess
import sys
from uuid import uuid4
from zipfile import ZipFile

from check_fixture import HERE, PINS


RUNTIME_PINS = {
    **PINS,
    "orchestrator": "e626fbd9737d07bda810eab61e8eaf24d1679973",
    "executor": "bd60f7d7afdabd61fc5632259aeef56838f683ba",
    "merge": "b9139046f5ce5ddfa68785df3899c7ae73c9611d",
    "control": "b0d571b29d429a949b707582568771073169aaf1",
}


def main(action, mode):
    root = HERE / f".{mode}-browser"
    port = "24189" if mode == "t19" else "24188"
    prefix = f"nusa-kb-{mode}-"
    state = root / "project"
    if action == "up":
        root.mkdir()
        state.write_text(f"{prefix}{uuid4().hex}", encoding="ascii")
    project = state.read_text(encoding="ascii")
    if not project.startswith(prefix) or len(project) != len(prefix) + 32:
        raise ValueError("Unexpected Compose project name")
    env = {key: value for key, value in os.environ.items() if not key.startswith("COMPOSE_")}
    env.update(T19_SNAPSHOT=str(root), T18_PORT=port, T17_KB=str(HERE), T18_FRONTEND=str(HERE.parent / "frontend"),
               T18_ROUTES=str(HERE.parent / "tests" / "fixtures" / "routes"),
               T18_BASE_COMPOSE=str(HERE / "fixture.compose.yaml"), COMPOSE_DISABLE_ENV_FILE="1")
    compose = ["docker", "compose", "-p", project, "--project-directory", str(root),
               "-f", str(HERE / "fixture.compose.yaml"), "-f", str(HERE / "web_fixture.compose.yaml")]
    if mode == "t19":
        compose.extend(("-f", str(HERE / "web_runtime.compose.yaml")))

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
        for folder, revision in (RUNTIME_PINS if mode == "t19" else PINS).items():
            archive = subprocess.check_output(
                ["git", "archive", "--format=zip", revision, folder], cwd=HERE.parent
            )
            with ZipFile(BytesIO(archive)) as snapshot:
                snapshot.extractall(root)
        (root / "proxy.yaml").write_bytes((HERE / "proxy.yaml").read_bytes())
        run("config", "--services")
        configured = True
        services = ["postgres", "fake", "proxy", "agent", "frontend"]
        if mode == "t19":
            services.append("trace")
        run("up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "150", *services)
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
                assert ports == {"8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": port}]}, ports
            else:
                assert attached == {f"{project}_default"}
                assert not ports, ports
        print(f"Read-only mounts and internal network verified. Browser: http://127.0.0.1:{port}/?fixture={mode}")
    except Exception:
        if configured:
            subprocess.run([*compose, "logs", "--tail", "25", "agent", "fake"], cwd=root, env=env)
            down()
        raise


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) not in (1, 2) or args[0] not in ("up", "down") or (len(args) == 2 and args[1] != "t19"):
        raise SystemExit("Usage: python -B kb/check_web_fixture.py up|down [t19]")
    main(args[0], args[1] if len(args) == 2 else "t18")
