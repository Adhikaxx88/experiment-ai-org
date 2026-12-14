"""Offline Runtime Broker acceptance against a new, isolated PostgreSQL database."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import uuid4

from check_t01 import WORKER_CHECK, port_map
from check_t07 import QuotaFixture, ROOT, docker
from init_env import initialize, PORT_KEYS, PASSWORD_KEYS


def check_runtime_network():
    project = "nusa-t10-" + uuid4().hex[:12]
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        shutil.copyfile(ROOT / ".env.example", folder / ".env.example")
        initialize(folder)
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("COMPOSE_") and key not in PASSWORD_KEYS | set(PORT_KEYS.values())}
        env.update(NUSA_BROKER_POLICY_PATH=str(ROOT / "policies/procurement-sim-v1.yaml"),
                   NUSA_CODEX_MODELS='{"small":"fake-codex"}')
        command = ["docker", "compose", "-p", project, "--env-file", str(folder / ".env"),
                   "-f", "compose.yaml", "-f", "compose.broker.yaml"]

        def compose(*args, capture=False):
            return subprocess.run([*command, *args], cwd=ROOT, env=env, check=True, text=True,
                                  stdout=subprocess.PIPE if capture else None).stdout

        cfg = json.loads(compose("config", "--format", "json", capture=True))
        if cfg["name"] != project:
            raise RuntimeError("unexpected Compose project")
        ports = port_map(cfg["services"])
        try:
            compose("up", "--build", "--wait", "--wait-timeout", "240", "worker")
            blocked = {}
            for name in ("postgres", "sandbox-runner", "subscription-gateway"):
                cid = compose("ps", "-q", name, capture=True).strip()
                result = subprocess.check_output(["docker", "inspect", "--format",
                                                  "{{json .NetworkSettings.Networks}}", cid], text=True)
                addresses = [n["IPAddress"] for n in json.loads(result).values() if n["IPAddress"]]
                if not addresses:
                    raise RuntimeError("missing isolated container address")
                blocked[name] = (ports[name], addresses)
            compose("exec", "-T", "worker", "python", "-c", WORKER_CHECK, json.dumps(blocked))
            compose("exec", "-T", "worker", "python", "-c",
                    "import http.client,os; c=http.client.HTTPConnection(os.environ['BROKER_ADDRESS']); "
                    "c.request('POST','/internal/v1/actions',b'{}',{'Content-Type':'application/json'}); "
                    "assert c.getresponse().status == 401")
        finally:
            compose("down", "--volumes", "--remove-orphans")


def main():
    with QuotaFixture() as fixture:
        docker("run", "--rm", "--network", fixture.database, *fixture.pg,
               "-e", "NUSA_T10_TEST_NONCE=" + fixture.nonce,
               "-e", "NUSA_T25_TEST_POLICY=/t25-policy.json",
               "-v", str(ROOT / "policies/procurement-sim-v1.yaml") + ":/t25-policy.json:ro",
               "-e", "GOPROXY=off", "-e", "GOTOOLCHAIN=local", "-e", "CGO_ENABLED=1",
               "--entrypoint", "go", fixture.go, "test", "-race", "-count=1",
               "-timeout=180s", "-v", "./internal/broker", "./internal/sandboxrunner", "./internal/sandbox")

    check_runtime_network()


if __name__ == "__main__":
    main()
