"""Validate, launch or test the default stack and the opt-in development overlay."""

import argparse
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

if __package__:
    from .init_env import HOST_KEYS, PASSWORD_KEYS, PORT_KEYS, initialize, template
else:
    from init_env import HOST_KEYS, PASSWORD_KEYS, PORT_KEYS, initialize, template

ROOT = Path(__file__).resolve().parents[1]
NETWORKS = {
    "web": {"edge"},
    "api": {"edge", "database"},
    "postgres": {"database"},
    "migrate": {"database"},
    "worker": {"dispatch"},
    "broker": {"dispatch", "sandbox", "provider"},
    "sandbox-runner": {"sandbox"},
    "subscription-gateway": {"provider"},
}
CORE = set(NETWORKS) - {"migrate"}
GO_SERVICES = {"api", "broker", "subscription-gateway", "sandbox-runner"}
DEV_BINDS = {
    "worker": {"worker/service.py": "/app/worker/service.py"},
    "web": {"frontend/src": "/app/src", "frontend/index.html": "/app/index.html"},
    **{name: {f"services/cmd/{name}": f"/src/cmd/{name}",
              "services/internal/health": "/src/internal/health"} for name in GO_SERVICES},
}
DEV_BINDS["subscription-gateway"]["services/internal/providers"] = "/src/internal/providers"


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def port_map(services):
    ports = {}
    for name in sorted(CORE):
        key = "PGPORT" if name == "postgres" else "PORT"
        value = services[name]["environment"][key]
        check(value.isascii() and value.isdecimal() and 1 <= int(value) <= 65535
              and str(int(value)) == value, f"Invalid {name} port")
        check(int(value) not in ports.values(), f"Duplicate container port {value} for {name}")
        ports[name] = int(value)
    return ports


def check_host_ports(services):
    # Only bind published loopback ports. Private ports need no reservation on the host.
    for name in HOST_KEYS:
        port = int(services[name]["ports"][0]["published"])
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                listener.bind(("127.0.0.1", port))
        except OSError as exc:
            raise RuntimeError(f"{name}: 127.0.0.1:{port} unavailable. "
                               f"Stop the existing service or set {HOST_KEYS[name]}.") from exc


def validate_sources(name, service, dev):
    allowed = DEV_BINDS.get(name, {}) if dev else {}
    mounts = service.get("volumes", [])
    if name == "api":
        private = [m for m in mounts if m.get("type") == "volume"]
        check(len(private) == 1 and private[0]["source"] == "evidence_private"
              and private[0]["target"] == "/evidence" and not private[0].get("read_only")
              and not private[0].get("volume", {}).get("nocopy"), "Invalid private evidence mount")
        mounts = [m for m in mounts if m not in private]
    check(len(mounts) == len(allowed), f"Unexpected mount count on {name}")
    for relative, target in allowed.items():
        path = ROOT / relative
        check(path.exists() and path.resolve() == path, f"Missing or redirected source {relative}")
        if name == "worker":
            check(path.is_file(), "Worker source must be a regular file")
        check(any(m.get("type") == "bind" and m.get("read_only") and m.get("target") == target
                  and Path(m["source"]) == path and not m.get("bind", {}).get("create_host_path")
                  for m in mounts), f"Expected read-only source {relative} on {name}")
    if name in DEV_BINDS:
        stage = service["build"].get("target")
        if dev:
            expected = "worker-dev" if name == "worker" else "dev"
        else:
            expected = "worker" if name == "worker" else None
        check(stage == expected, f"Unexpected build target for {name}")


def validate(config, dev=False):
    services = config["services"]
    check(set(services) == set(NETWORKS), "Expected seven services and one migration job")
    internal = port_map(services)
    published = set()
    for net in ("database", "dispatch", "sandbox", "provider"):
        check(config["networks"][net].get("internal"), f"{net} must be internal")
    for name, service in services.items():
        check(set(service["networks"]) == NETWORKS[name], f"Unexpected network for {name}")
        ports = service.get("ports", [])
        if name in HOST_KEYS:
            check(len(ports) == 1 and ports[0]["host_ip"] == "127.0.0.1"
                  and ports[0]["target"] == internal[name], f"Invalid loopback mapping for {name}")
            port = int(ports[0]["published"])
            check(1 <= port <= 65535 and port not in published, f"Invalid or duplicate host port {port}")
            published.add(port)
        else:
            check(not ports, f"{name} must not publish ports")
        if name in CORE:
            probe = service.get("healthcheck", {})
            check(probe.get("test") and not probe.get("disable"), f"{name} missing health check")
        if name != "postgres":
            check(service.get("read_only") and service.get("user") == "65532:65532"
                  and "ALL" in service.get("cap_drop", []) and not service.get("cap_add")
                  and not service.get("privileged") and not service.get("network_mode")
                  and "no-new-privileges:true" in service.get("security_opt", []),
                  f"Invalid permissions for {name}")
            validate_sources(name, service, dev)
    endpoints = {
        "web": {"API_ADDRESS": f"api:{internal['api']}"},
        "broker": {"GATEWAY_URL": f"http://subscription-gateway:{internal['subscription-gateway']}",
                   "RUNNER_URL": f"http://sandbox-runner:{internal['sandbox-runner']}"},
        "api": {"PGHOST": "postgres", "PGPORT": str(internal["postgres"])},
        "migrate": {"NUSA_POSTGRES_PORT": str(internal["postgres"])},
    }
    for name, expected in endpoints.items():
        for key, value in expected.items():
            check(services[name]["environment"].get(key) == value, f"Incorrect {name} {key}")
    gateway = services["subscription-gateway"]
    check(gateway["environment"].get("NUSA_CODEX_ENABLED") == "0"
          and set(gateway["environment"]) == {"PORT", "NUSA_CODEX_ENABLED", *({"HOME", "GOPROXY", "GOTOOLCHAIN", "GOCACHE", "GOMAXPROCS", "SERVICE"} & set(gateway["environment"]))}
          and not gateway.get("secrets"), "Default gateway must be offline and unconfigured")
    expected_dockerfile = "docker/go.Dockerfile" if dev else "docker/subscription-gateway.Dockerfile"
    check(gateway["build"].get("dockerfile") == expected_dockerfile,
          "Unexpected gateway build image")
    worker_env = {"PORT": str(internal["worker"]), "BROKER_ADDRESS": f"broker:{internal['broker']}"}
    check(services["worker"].get("environment") == worker_env
          and not any(services["worker"].get(k) for k in
                      ("secrets", "configs", "devices", "extra_hosts", "volumes_from", "pid")),
          "Worker may only connect to the broker")
    check(set(config["volumes"]) == {"postgres_pgvector_data", "evidence_private"}, "Unexpected volume")
    check(config["volumes"]["evidence_private"] == {"name": config["name"] + "_evidence_private"},
          "Refusing shared evidence volume")
    api = services["api"]["environment"]
    check(api["NUSA_ARTIFACT_DIR"] == "/evidence/data" and 1 <= int(api["NUSA_RETENTION_DAYS"]) <= 3650,
          "Invalid evidence configuration")
    volume = config["volumes"]["postgres_pgvector_data"]
    check(volume == {"name": config["name"] + "_postgres_pgvector_data"},
          "Refusing a non-project or external database volume")
    mounts = services["postgres"]["volumes"]
    check(len(mounts) == 1 and mounts[0]["type"] == "volume"
          and mounts[0]["source"] == "postgres_pgvector_data"
          and mounts[0]["target"] == "/var/lib/postgresql/data", "Unexpected database mount")
    for name, deps in {
        "migrate": ["postgres"], "api": ["migrate"], "sandbox-runner": ["migrate"],
        "subscription-gateway": ["migrate"], "broker": ["sandbox-runner", "subscription-gateway"],
        "worker": ["broker"], "web": ["api", "worker"],
    }.items():
        for dep in deps:
            condition = "service_completed_successfully" if dep == "migrate" else "service_healthy"
            entry = services[name]["depends_on"][dep]
            check(entry["condition"] == condition and entry.get("required", True),
                  f"Missing boot dependency {name} on {dep}")


# Run inside the actual worker. Test reachability by container IP even if DNS is hidden.
WORKER_CHECK = """
import json, os, socket, sys
from pathlib import Path
from worker.service import ready
if os.getuid() == 0 or not ready(os.environ['BROKER_ADDRESS']):
    sys.exit('Worker user or broker probe failed')
if any(Path(path).exists() for path in ('/var/run/docker.sock', '/run/docker.sock', '/run/secrets')):
    sys.exit('Unexpected socket or secrets')
if any(key.startswith(('PG', 'POSTGRES_', 'NUSA_POSTGRES_', 'CODEX_', 'OPENAI_', 'ANTHROPIC_',
                       'LANGSMITH_', 'LITELLM_', 'DOCKER_')) for key in os.environ):
    sys.exit('Unexpected credential or runtime configuration')
for name, (port, addresses) in json.loads(sys.argv[1]).items():
    for target in [name, *addresses]:
        try:
            with socket.create_connection((target, port), timeout=1):
                sys.exit('Direct worker access to ' + name)
        except OSError:
            pass
"""


def verify_stack(dc, ports, dev):
    check(set(dc("ps", "--services", "--status", "running").split()) == CORE,
          "The seven core containers are not running")
    for name in sorted(CORE | {"migrate"}):
        cid = dc("ps", "-aq", name)
        status = json.loads(subprocess.check_output(
            ["docker", "inspect", "-f", "{{json .State}}", cid], text=True))
        if name == "migrate":
            check(status["Status"] == "exited" and status["ExitCode"] == 0, "Migration failed")
        else:
            check(status["Health"]["Status"] == "healthy", f"{name} not healthy")

    for service, prefix in (("web", "/api"), ("api", "")):
        host, port = dc("port", service, str(ports[service])).rsplit(":", 1)
        check(host == "127.0.0.1", "Unexpected host exposure")
        for path in (["/"] if service == "web" else []) + [prefix + "/health", prefix + "/ready"]:
            conn = http.client.HTTPConnection(host, int(port), timeout=6)
            try:
                conn.request("GET", path)
                response = conn.getresponse()
                body = response.read()
                if path == "/":
                    check((b"/@vite/client" in body) == dev, "Unexpected web server mode")
                check(response.status == 200 and (b'id="root"' in body if path == "/"
                      else json.loads(body) == {"status": "ok"}), f"Failed {service} {path}")
            finally:
                conn.close()

    # The API probes writability on startup. Verify exclusive project-volume
    # ownership and a real worker -> broker -> gateway span across containers.
    for name in sorted(CORE):
        mounts = json.loads(subprocess.check_output([
            "docker", "inspect", "-f", "{{json .Mounts}}", dc("ps", "-q", name)
        ], text=True))
        private = [m for m in mounts if m.get("Name", "").endswith("_evidence_private")]
        check(len(private) == int(name == "api"), f"Unexpected evidence volume on {name}")
        if private:
            check(private[0]["Destination"] == "/evidence" and private[0]["RW"], "Wrong evidence mount")
    trace = uuid4().hex
    dc("exec", "-T", "worker", "python", "-c", """
import http.client, os, sys
conn = http.client.HTTPConnection("127.0.0.1", int(os.environ["PORT"]), timeout=6)
conn.request("GET", "/ready", headers={"traceparent": "00-"+sys.argv[1]+"-1234567890abcdef-01"})
response = conn.getresponse()
assert response.status == 200 and response.getheader("traceparent").split("-")[1] == sys.argv[1]
response.read()
""", trace)
    for name in ("worker", "broker", "subscription-gateway", "sandbox-runner"):
        container = dc("ps", "-q", name)
        for _ in range(10):
            logs = subprocess.check_output(["docker", "logs", "--tail", "40", container],
                                           stderr=subprocess.STDOUT, text=True)
            if trace in logs:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError(f"Missing private trace on {name}")
    print("PASS T03 private volume and local trace", flush=True)

    blocked = {}
    for name in sorted(CORE - {"worker", "broker"}):
        nets = json.loads(subprocess.check_output([
            "docker", "inspect", "-f", "{{json .NetworkSettings.Networks}}", dc("ps", "-q", name)
        ], text=True))
        addresses = [n["IPAddress"] for n in nets.values() if n["IPAddress"]]
        check(addresses, f"No private IP for {name}")
        blocked[name] = (ports[name], addresses)
    dc("exec", "-T", "worker", "python", "-c", WORKER_CHECK, json.dumps(blocked))
    print("PASS seven healthy services, migration, loopback UI/API, worker isolation", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", action="store_true", help="Use the local development overlay")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--static", action="store_true", help="Validate both Compose configurations without a daemon")
    mode.add_argument("--preflight", action="store_true", help="Also check host port availability")
    mode.add_argument("--start", action="store_true", help="Check ports and start the selected stack")
    args = parser.parse_args()
    disposable = not (args.start or args.static or args.preflight)
    with tempfile.TemporaryDirectory() as directory:
        run(args, disposable, Path(directory))


def run(args, disposable, scratch):
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    defaults = template(ROOT)
    shutil.copyfile(ROOT / ".env.example", scratch / ".env.example")
    initialize(scratch)
    generated = scratch / ".env"
    command = ["docker", "compose"] if shutil.which("docker") else ["docker-compose"]
    command.extend(["-f", "compose.yaml"])
    if disposable:
        project = "nusa-t01-" + uuid4().hex[:12]
        for key in set(PORT_KEYS.values()) | PASSWORD_KEYS:
            env.pop(key, None)
        command.extend(["--env-file", str(generated), "-p", project])
    else:
        command.extend(["--env-file", ".env.example" if args.start else str(generated)])
        if (ROOT / ".env").is_file():
            command.extend(["--env-file", ".env"])

    def dc(*params, capture=True):
        result = subprocess.run([*command, *params], cwd=ROOT, env=env, check=True, text=True,
                                stdout=subprocess.PIPE if capture else None)
        return result.stdout.strip() if capture else None

    def sql(statement):
        return dc("exec", "-T", "postgres", "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
                  "-U", "nusa", "-d", "nusa", "-c", statement)

    wait = "300" if args.dev else "180"
    if args.static or not args.dev:
        config = json.loads(dc("config", "--format", "json"))
        validate(config)
        print("PASS default Compose configuration", flush=True)
    if args.static or args.dev:
        command.extend(["-f", "compose.dev.yaml"])
        config = json.loads(dc("config", "--format", "json"))
        validate(config, dev=True)
        print("PASS development Compose configuration", flush=True)
    if disposable:
        check(config["name"] == project, "Wrong project name")
        actual = port_map(config["services"])
        check(all(str(actual[name]) == defaults[key] for name, key in PORT_KEYS.items()),
              "Initialized ports do not match .env.example")
    print("PASS environment initialization, Compose topology and startup conditions", flush=True)
    if args.static:
        return
    services = config["services"]
    check_host_ports(services)
    for name in HOST_KEYS:
        print(f"{name} port available: http://127.0.0.1:{services[name]['ports'][0]['published']}", flush=True)
    if args.preflight:
        return
    if args.start:
        dc("up", "--build", "--wait", "--wait-timeout", wait, capture=False)
        return
    ports = port_map(services)
    if not shutil.which("docker"):
        sys.exit("T01 Docker acceptance requires the Docker CLI and a running local daemon.")
    dc("version", "--short", capture=False)
    subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], check=True)
    print(f"Temporary Compose project {project}", flush=True)
    try:
        dc("up", "--build", "--wait", "--wait-timeout", wait, capture=False)
        verify_stack(dc, ports, args.dev)
        marker = uuid4()
        sql(f"INSERT INTO public.projects(id,name,repo_path) VALUES ('{marker}','{marker}','t01')")
        for shutdown in ("stop", "down"):
            dc(shutdown, capture=False)
            dc("up", "--no-build", "--wait", "--wait-timeout", wait, capture=False)
            verify_stack(dc, ports, args.dev)
            check(sql(f"SELECT name FROM public.projects WHERE id = '{marker}'") == str(marker),
                  f"PostgreSQL lost the test row after {shutdown}")
            print(f"PASS persistence after {shutdown} and up", flush=True)
    except Exception:
        dc("ps", "-a", capture=False)
        dc("logs", "--tail", "25", "migrate", "api", "web", capture=False)
        raise
    finally:
        # Only this generated project's disposable volume. Never use the user's .env.
        dc("down", "--volumes", capture=False)
    print("PASS T01 development Docker acceptance" if args.dev else "PASS T01 Docker acceptance")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, RuntimeError, ValueError, http.client.HTTPException) as exc:
        sys.exit(f"T01 verification failed: {exc}")
