"""Disposable HTTP acceptance. Run via check.sh from the repository."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
import uuid

import jsonschema
import yaml

root = Path(sys.argv[1])
spec = yaml.safe_load(Path("contracts/openapi.yaml").read_text())
schemas = spec["components"]["schemas"]
base = json.loads(Path("contracts/v1/contracts.schema.json").read_text())
for name, schema in base["$defs"].items():
    assert schemas[name] == json.loads(json.dumps(schema).replace("#/$defs/", "#/components/schemas/"))
for schema in schemas.values():
    jsonschema.Draft202012Validator.check_schema(schema)
case = json.loads(Path("tests/t02/records.json").read_text())["Case"]
project = case["scope"]["project"]
grants, keys, sessions, exercised = [], {}, {}, set()
for role, actor in [("admin", "admin"), ("owner", "owner-a"), ("owner", "other"),
                    ("worker", "python"), ("approver", "human"), ("approver", "wrong"),
                    ("owner", "outside"), ("auditor", "reader")]:
    keys[actor] = secrets.token_hex(32)
    grants.append(dict(project=project if actor != "outside" else str(uuid.uuid4()), actor=actor,
                       role=role, sha256=hashlib.sha256(keys[actor].encode()).hexdigest()))


def validate(data, schema):
    jsonschema.Draft202012Validator({"components": spec["components"], **schema}).validate(data)


def sql(stmt):
    return subprocess.check_output(["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", stmt], text=True).strip()


def call(actor, method, path, code=200, body=None, headers=None, token=None):
    url = "/api/v1/" + path
    route = next(p for p in spec["paths"] if re.fullmatch(re.sub(r"{[^}]+}", "[^/]+", p), url))
    op = spec["paths"][route][method.lower()]
    opts = {"Authorization": "Bearer " + (token or sessions[actor]), **(headers or {})}
    if body is not None:
        opts["Content-Type"] = "application/json"
        if code < 400:
            validate(body, op["requestBody"]["content"]["application/json"]["schema"])
        body = json.dumps(body) if isinstance(body, dict) else body
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, url, body, opts)
        resp = conn.getresponse()
        assert resp.status == code, (method, path, code, resp.status, resp.read()[:150])
        if code < 400:
            exercised.add(op["operationId"])
        desc = op["responses"][str(code)]
        if code == 204:
            assert not resp.read()
            return
        if "text/event-stream" in desc.get("content", {}):
            assert resp.getheader("Content-Type") == "text/event-stream"
            seq = []
            while True:
                line = resp.readline()
                assert line and b"preview" not in line.lower()
                if line.startswith(b"id: "):
                    seq.append(int(line[4:]))
                if line.startswith(b"data: "):
                    obj = json.loads(line[6:])
                    if "seq" in obj:
                        validate(obj, schemas["Event"])
                        assert obj["seq"] == seq[-1]
                    else:
                        validate(obj, schemas["Run"])
                        return seq, obj["status"]
        value = json.loads(resp.read())
        if code >= 400:
            desc = spec["components"]["responses"]["Failure"]
        validate(value, desc["content"]["application/json"]["schema"])
        if "binding_hash" in value:
            assert resp.getheader("ETag") == '"' + value["binding_hash"] + '"'
        return value
    finally:
        conn.close()


def login(actor):
    sessions[actor] = call(actor, "POST", "session", 201, token=keys[actor])["token"]


def health(path, code=200):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        assert resp.status == code, (path, resp.status)
        if code == 200:
            exercised.add(spec["paths"][path]["get"]["operationId"])
            assert json.loads(resp.read()) == {"status": "ok"}
    finally:
        conn.close()


@contextmanager
def launch(legacy=False):
    global port
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = ([".venv/bin/python", "-m", "uvicorn", "backend.agent:app", "--host", "127.0.0.1",
            "--port", str(port)] if legacy else [str(root / "api"), "loopback"])
    env = dict(os.environ, NUSA_API_GRANTS=json.dumps(grants), PORT=str(port))
    proc = subprocess.Popen(cmd, env=env)
    try:
        for _ in range(150):
            try:
                health("/health")
                break
            except ConnectionRefusedError:
                time.sleep(.05)
        health("/ready")
        for p in ["/t18/runs", "/t19/runs", "/api/v1/preview"]:
            health(p, 404)
        if not legacy:
            for actor in keys:
                login(actor)
        yield
    finally:
        proc.terminate()
        assert proc.wait(timeout=8) in (0, -15)


def seed(phase, run, action=""):
    subprocess.run([root / "seed", "-test.run=^TestMockBoundary$"], cwd="services/internal/api",
                   env=dict(os.environ, NUSA_T04_PHASE=phase, NUSA_T04_RUN=run,
                            NUSA_T04_ACTION=action), check=True)


def create(key):
    return call("owner-a", "POST", "runs", 202, case | {"case_id": key}, {"Idempotency-Key": key})["run_id"]


def worker(path, code=200):
    # Start a fresh, credential-isolated Python worker for each claim.
    raw = subprocess.check_output([sys.executable, "-I", "-c", """
import http.client, json, sys
conn = http.client.HTTPConnection('127.0.0.1', int(sys.argv[1]), timeout=5)
conn.request('POST', '/api/v1/claims', headers={'Authorization':'Bearer '+sys.stdin.read()})
r = conn.getresponse()
assert r.status == int(sys.argv[2]), r.status
print(r.read().decode())
""", str(port), str(code)], input=sessions["python"], text=True, env={})
    data = json.loads(raw)
    validate(data, schemas["Claim" if code == 200 else "Error"])
    if code == 200:
        exercised.add("claim")
        assert data["run_id"] == path
        return data["generation"]


def graph(run):
    task = json.loads(Path("tests/t02/records.json").read_text())["Task"]
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    for key, deps, objective in [(first, [], "Check stock"), (second, [first], "Compare quotes")]:
        brief = task | dict(run_id=run, task_id=key, objective=objective, depends_on=deps)
        validate(brief, schemas["Task"])
        sql(f"INSERT INTO subtasks(id,run_id,brief) VALUES('{key}','{run}','{json.dumps(brief)}')")
    sql(f"INSERT INTO subtask_dependencies(run_id,subtask_id,depends_on_subtask_id) "
        f"VALUES('{run}','{second}','{first}')")
    return first, second


def workspace(run):
    url = "runs/" + run + "/tasks"
    assert call("owner-a", "GET", url) == []
    first, second = graph(run)
    sql(f"UPDATE subtasks SET status='running', branch_name='private' WHERE id='{second}'")
    tasks = call("owner-a", "GET", url)
    assert len(tasks) == 2 and tasks[1]["status"] == "RUNNING"
    assert tasks[1]["task"]["depends_on"] == [first] and "private" not in json.dumps(tasks)
    assert call("owner-a", "GET", "runs")[0]["run_id"] == run
    for actor in ["outside", "other", "reader", "python", "human"]:
        call(actor, "GET", url, 403)
    assert call("other", "GET", "runs") == call("outside", "GET", "runs") == []
    call("python", "GET", "runs", 403)
    detail = "runs/" + run
    owner_snapshot = call("owner-a", "GET", detail)
    absent = call("owner-a", "GET", "runs/" + str(uuid.uuid4()), 403)
    assert absent["error"]["code"] == "FORBIDDEN"
    for actor in ["outside", "other", "reader"]:
        denied = call(actor, "GET", detail, 403)
        assert denied["error"]["code"] == absent["error"]["code"]
    sql(f"INSERT INTO evidence_readers VALUES('{project}', 'reader')")
    assert call("reader", "GET", url) == tasks
    assert call("reader", "GET", detail) == owner_snapshot
    sql(f"DELETE FROM evidence_readers WHERE project_id='{project}' AND actor='reader'")
    call("reader", "GET", url, 403)
    revoked = call("reader", "GET", detail, 403)
    assert revoked["error"]["code"] == absent["error"]["code"]

    old_owner_token = sessions["owner-a"]
    call("owner-a", "DELETE", "session", 204)
    assert call("owner-a", "GET", detail, 401, token=old_owner_token)["error"]["code"] == "UNAUTHENTICATED"
    login("owner-a")
    assert call("owner-a", "GET", detail) == owner_snapshot
    sql(f"DELETE FROM subtask_dependencies WHERE subtask_id='{second}'")
    call("owner-a", "GET", url, 503)
    sql(f"DELETE FROM subtasks WHERE run_id='{run}'")


def test():
    with launch(True):
        pass
    with launch():
        call("admin", "POST", "project", 201, {"name": "demo"})
        call("admin", "PUT", "project", 200, {"name": "renamed"})
        assert call("owner-a", "GET", "project")["name"] == "renamed"
        for kind in ["kb", "policies"]:
            doc = kind + "/" + str(uuid.uuid4())
            call("admin", "POST", doc, 201, {"content": "first"})
            call("admin", "PUT", doc, 200, {"content": "second"})
            assert call("owner-a", "GET", doc)["content"] == "second"
            call("outside", "GET", doc, 403)
            call("admin", "DELETE", "project", 409)
            call("admin", "DELETE", doc, 204)
        call("admin", "DELETE", "project", 204)
        call("admin", "POST", "project", 201, {"name": "new"})
        call("owner-a", "POST", "runs", 400, case)
        hdr = {"Idempotency-Key": "parallel"}
        call("owner-a", "POST", "runs", 400, case | {"oracle": "x"}, hdr)
        call("owner-a", "POST", "runs", 400, '{"goal":"duplicate",' + json.dumps(case)[1:], hdr)
        call("other", "POST", "runs", 403, case, hdr)
        call("outside", "POST", "runs", 403, case, hdr)
        with ThreadPoolExecutor(12) as pool:
            runs = set(pool.map(create, ["parallel"] * 12))
        assert len(runs) == 1 and sql("select count(*) from runs") == sql("select count(*) from outbox") == "1"
        call("owner-a", "POST", "runs", 409, case, hdr)
        path = "runs/" + runs.pop()
        workspace(path.split("/")[1])
        assert call("owner-a", "GET", "cases/parallel")["case_id"] == "parallel"
        for user in ["outside", "other", "reader", "python"]:
            call(user, "GET", path, 403)
        assert call("owner-a", "GET", path)["status"] == "QUEUED"
        assert call("owner-a", "GET", path+"/events") == ([1], "QUEUED")
        call("owner-a", "GET", path+"/events", 400, headers={"Last-Event-ID": "-1"})
        call("owner-a", "GET", path+"/events", 409, headers={"Last-Event-ID": "2"})
        call("other", "POST", path+"/cancel", 403)
        call("owner-a", "POST", path+"/cancel", 202)
        assert call("owner-a", "GET", path+"/events", headers={"Last-Event-ID": "1"}) == ([], "STOPPING")
        worker("", 409)
        call("other", "DELETE", "session", 204)
        call("other", "GET", path, 401)
        sql(f"INSERT INTO identities VALUES('{project}','buyer','human',true);"
            f"INSERT INTO policy_versions VALUES('{project}','policy-1',sha256('fake'));")
        run = create("hold")
        assert worker(run) == 1
        worker("", 409)
        sql("update run_leases set expires_at=now()-interval '1 second'")
        assert worker(run) == 2
        path = "runs/" + run
        call("python", "POST", path+"/heartbeat", 403, headers={"Lease-Generation": "1"})
        seed("hold", run)
        assert call("owner-a", "GET", path)["status"] == "WAITING_APPROVAL"
        old = sessions["owner-a"]
    with launch():
        call("owner-a", "GET", path, 401, token=old)
        worker("", 409)
        assert call("python", "POST", path+"/heartbeat", headers={"Lease-Generation": "2"})["status"] == "WAITING_APPROVAL"
        for answer in ["APPROVED", "DENIED"]:
            if answer == "DENIED":
                run = create("deny")
                path = "runs/" + run
                worker(run)
                seed("hold", run)
            assert call("owner-a", "GET", path+"/events", headers={"Last-Event-ID":"1"}) == ([2,3], "WAITING_APPROVAL")
            action = call("owner-a", "GET", path)["approvals"][0]
            url = path + "/approvals/" + action
            assert call("wrong", "GET", "approvals") == []
            assert call("human", "GET", "approvals")[0]["action_id"] == action
            binding = call("human", "GET", url)["binding_hash"]
            hdr = {"If-Match": '"' + binding + '"'}
            data = {"decision":answer}
            call("wrong", "POST", url, 403, data, hdr)
            call("human", "POST", url, 409, data, {"If-Match":"bad"})
            call("human", "POST", url, 200, data, hdr)
            call("human", "POST", url, 409, data, hdr)
            if answer == "APPROVED":
                seed("result", run, action)
                sql(f"""UPDATE runs SET total_input_tokens=5, result='{{"public_summary":"ok","private":"hidden"}}' WHERE id='{run}';
                    INSERT INTO benchmark_runs VALUES('{project}','{run}','mock','v1');""")
                result = call("owner-a", "GET", "benchmarks/"+run)
                assert result["result"] == {"summary":"ok"} and result["usage"]["input_tokens"] == 5
                detail = call("owner-a", "GET", path)
                assert detail["status"] == "COMPLETED"
                assert detail["result"] == {"summary": "ok"}
                assert detail["usage"]["input_tokens"] == 5
                assert detail["benchmark"] == {"suite": "mock", "dataset_version": "v1"}
                assert detail["approvals"] == [] and detail["artifacts"] == result["artifacts"]
                artifact = path+"/artifacts/"+result["artifacts"][0]
                assert call("owner-a", "GET", artifact)["status"] == "VERIFIED"
                call("other", "GET", artifact, 403)
                assert call("owner-a", "GET", path+"/events", headers={"Last-Event-ID":"3"}) == ([4,5,6,7],"COMPLETED")
            else:
                assert call("owner-a", "GET", path)["status"] == "FAILED"
        assert exercised == {op["operationId"] for ops in spec["paths"].values() for op in ops.values()}
        print("PASS FastAPI compatibility, restart, claims, SSE, approvals, CRUD and", len(exercised), "OpenAPI operations")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert os.environ["PGHOST"] == "127.0.0.1" and sql("SELECT marker FROM t04_test_cluster") == "t"
    test()
