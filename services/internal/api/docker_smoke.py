"""T04-M01. Local Docker only. No token in Compose, files, argv or output."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import uuid

project = "nusa-t04-" + secrets.token_hex(8)
case = json.loads(Path("tests/t02/records.json").read_text())["Case"]
grants, keys = [], {}
for role, actor in [("admin", "admin"), ("owner", case["owner"])]:
    keys[role] = secrets.token_hex(32)
    grants.append(dict(project=case["scope"]["project"], actor=actor, role=role,
                       sha256=hashlib.sha256(keys[role].encode()).hexdigest()))
overlay = json.dumps({"services": {"api": {"environment": {"NUSA_API_GRANTS": json.dumps(grants)}}}})
static = "--static" in sys.argv
web = "--web" in sys.argv


def compose(*args):
    cmd = ["docker-compose"] if static else ["docker", "compose"]
    return subprocess.check_output(cmd + ["-p", project, "-f", "compose.yaml", "-f", "-", *args],
                                   input=overlay, text=True)


def call(method, path, auth, code, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        headers = {"Authorization": "Bearer " + auth}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if method == "POST" and path == "runs":
            headers["Idempotency-Key"] = "docker-test"
        conn.request(method, "/api/v1/" + path, json.dumps(body) if body else None, headers)
        res = conn.getresponse()
        if res.status != code:
            raise RuntimeError((method, path, res.status))
        if path.endswith("/events"):
            assert res.getheader("Content-Type") == "text/event-stream"
            assert res.readline().startswith(b"id: 1")
            return
        return json.loads(res.read())
    finally:
        conn.close()


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in ([], ["--static"], ["--web"], ["--web", "--static"]):
        raise SystemExit("Use a normal Python interpreter and optional --web and --static")
    if not static and os.getenv("DOCKER_HOST"):
        raise SystemExit("Use the local Docker context")
    config = json.loads(compose("config", "--format", "json"))
    assert config["name"] == project
    assert all(v["name"] == project+"_"+k and not v.get("external") for k,v in config["volumes"].items())
    api = config["services"]["api"]
    assert json.loads(api["environment"]["NUSA_API_GRANTS"]) == grants
    assert api["ports"][0]["host_ip"] == "127.0.0.1"
    port = int(api["ports"][0]["published"])
    if web:
        browser = config["services"]["web"]
        assert browser["ports"][0]["host_ip"] == "127.0.0.1"
        assert "NUSA_API_GRANTS" not in browser["environment"]
        port = int(browser["ports"][0]["published"])
    if static:
        print("PASS T05 web configuration" if web else "PASS T04 isolated Compose configuration")
        sys.exit(0)
    try:
        compose("up", "--build", "--wait", "--wait-timeout", "600", "web" if web else "api")
        admin = call("POST", "session", keys["admin"], 201)["token"]
        call("POST", "project", admin, 201, {"name":"t04"})
        owner = call("POST", "session", keys["owner"], 201)["token"]
        run = call("POST", "runs", owner, 202, case)["run_id"]
        if web:
            assert call("GET", "runs", owner, 200)[0]["run_id"] == run
            assert call("GET", "runs/"+run+"/tasks", owner, 200) == []
            call("GET", "runs/"+run+"/events", owner, 200)
        compose("restart", "api")
        for _ in range(60):
            try:
                if web:
                    probe = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        probe.request("GET", "/api/ready")
                        if probe.getresponse().status != 200:
                            time.sleep(1)
                            continue
                    finally:
                        probe.close()
                call("GET", "runs/"+run, owner, 401)
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("API unavailable after restart")
        owner = call("POST", "session", keys["owner"], 201)["token"]
        assert call("POST", "runs", owner, 202, case)["run_id"] == run
        call("POST", "runs/"+run+"/cancel", owner, 202)
        assert call("GET", "runs/"+run, owner, 200)["status"] == "STOPPING"
    finally:
        compose("down", "--volumes")
    print("PASS T05 Docker web" if web else "PASS T04 Docker")
