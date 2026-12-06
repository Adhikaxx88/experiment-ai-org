"""Run T26-a acceptance with cached images, a private network and retained test volume."""

from ipaddress import ip_network
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]


def docker(*args, capture=False, env=None, check=True):
    result = subprocess.run(
        ["docker", *args], cwd=ROOT, env=env, text=True, check=check,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout if capture else result.returncode


def main():
    docker("network", "ls")
    network_ids = docker("network", "ls", "-q", capture=True).split()
    networks = json.loads(docker("network", "inspect", *network_ids, capture=True))
    used = [ip_network(config["Subnet"]) for network in networks
            for config in network["IPAM"]["Config"] or [] if "Subnet" in config]
    candidates = (ip_network(f"10.253.{slot}.0/24") for slot in range(54, 58))
    subnet = next((subnet for subnet in candidates if not any(
        subnet.version == other.version and subnet.overlaps(other) for other in used
    )), None)
    if subnet is None:
        raise RuntimeError("No free subnet in the approved local fixture range")
    project = "nusa-t26a-" + uuid4().hex[:10]
    env = {
        **os.environ, "COMPOSE_DISABLE_ENV_FILE": "1", "COMPOSE_ENV_FILES": "",
        "T26_FIXTURE_SUBNET": str(subnet),
    }
    compose = ("compose", "-p", project, "-f", "migration/t26.compose.yaml")
    print(f"T26-a project={project} subnet={subnet}", flush=True)
    try:
        docker(*compose, "up", "-d", "--no-build", "--pull", "never", "--wait",
               "--wait-timeout", "45", "postgres", env=env)
        docker(*compose, "run", "--rm", "--no-deps", "--pull", "never", "-T", "probe",
               "python", "-B", "-m", "migration.t26_probe", env=env)
        logs = docker(*compose, "logs", "--no-color", "postgres", env=env, capture=True)
        assert not any("[t26-agent]" in line and "statement:" in line for line in logs.splitlines()), (
            "Readiness process issued unexpected DDL"
        )
        print("No DDL from any agent startup or readiness probe", flush=True)
    finally:
        docker(*compose, "down", env=env)
        for resource in (("ps", "-aq"), ("network", "ls", "-q")):
            assert not docker(*resource, "--filter", f"label=com.docker.compose.project={project}",
                              env=env, capture=True).strip()
        print(f"Cleaned {project} containers/network, retained volume {project}_t26_data", flush=True)


if __name__ == "__main__":
    main()
