"""Isolated Docker acceptance for the real Go entrypoint; never call a live provider."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4
from check_t07 import QuotaFixture

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "t06-synthetic-acceptance-token-0123456789"
FAKE = r'''#!/bin/sh
set -eu
[ -z "${OPENAI_API_KEY:-}" ]
[ -z "${NUSA_GATEWAY_TOKEN_FILE:-}" ]
[ "$HOME" = "$PWD" ]
case "$1" in
login)
    printf 'Logged in using ChatGPT\n'
    exit 0
    ;;
exec)
    ;;
*) exit 9 ;;
esac
case " $* " in *" --ephemeral "*) ;; *) exit 8;; esac
case " $* " in *" --sandbox read-only "*) ;; *) exit 8;; esac
case " $* " in *" --json "*) ;; *) exit 8;; esac
printf 'call\\n' >> "$CODEX_HOME/fake_calls"
prompt=$(cat)
case "$prompt" in
hold) sleep 30 & wait ;;
rate) printf '%s\n' '{"type":"error","message":"429 too many requests"}'; exit 1 ;;
broken) printf '%s\n' '{invalid'; exit 0 ;;
esac
printf '%s\n' '{"type":"thread.started","thread_id":"synthetic"}' \
    '{"type":"turn.started"}' \
    '{"type":"item.completed","item":{"type":"agent_message","text":"{\"score\":1}"}}' \
    '{"type":"turn.completed","usage":{"input_tokens":5,"output_tokens":4}}'
'''
JS = r'''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const token = fs.readFileSync('/fixture/token', 'utf8').trim();
const base = 'http://127.0.0.1:1589';
const headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'};
const req = {request_id:'judge1',project_id:'10000000-0000-4000-a000-000000000001',run_id:'20000000-0000-4000-a000-000000000002',agent_id:'judge',purpose:'judge',provider:'codex',model:'test',prompt:'ok',
  schema:{type:'object',properties:{score:{type:'integer'}},required:['score'],additionalProperties:false}};
async function call(path, method='GET', body, want=200, auth=true) {
  const r=await fetch(base+path,{method,headers:auth?headers:{'Content-Type':'application/json'},
    body:body===undefined?undefined:typeof body==='string'?body:JSON.stringify(body),signal:AbortSignal.timeout(5000)});
  const b=await r.json();
  assert.equal(r.status,want,JSON.stringify(b));
  assert.equal(r.headers.get('cache-control'),'no-store');
  assert.ok(!JSON.stringify(b).includes(token));
  return b;
}
async function terminal(id,want){
  for(let i=0;i<100;i++){
    const j=await call('/v1/jobs/'+id);
    if(!['running','cancelling'].includes(j.status)){assert.equal(j.status,want);return j;}
    await new Promise(r=>setTimeout(r,100));
  }
  throw Error('job did not finish');
}
const usagePath='/v1/usage?project_id='+req.project_id+'&run_id='+req.run_id+'&agent_id='+req.agent_id;
function calls(){try{return fs.readFileSync('/gateway-private/codex-home/fake_calls','utf8').trim().split('\n').length;}catch{return 0;}}
async function waitCalls(n){for(let i=0;i<100;i++){if(calls()>=n)return;await new Promise(r=>setTimeout(r,50));}throw Error('fake CLI not dispatched');}
async function usage(total){const u=await call(usagePath);assert.equal(u.counts.total_calls,total);assert.equal(u.cost_basis,'N/A');assert.equal(u.subscription_usd_per_call,null);return u;}
async function main(){
  assert.equal((await call('/health')).status,'ok');
  assert.equal((await call('/ready')).execution,'configured');
  if(process.argv[2]==='outage'){
    await call('/v1/jobs','POST',{...req,request_id:'unavailable'},503);
    assert.equal(calls(),5);
    return;
  }
  if(process.argv[2]==='restart'){
    const j=await call('/v1/jobs','POST',req,200);
    assert.equal(j.job_id,process.argv[3]);
    assert.equal(j.error.code,'job_result_unavailable_after_restart');
    assert.equal(j.result,undefined);
    await usage(5);assert.equal(calls(),5);
    console.log('PASS T06/T07 restart replay');
    return;
  }
  await call('/v1/providers','GET',undefined,401,false);
  await call(usagePath,'GET',undefined,401,false);
  await call(usagePath.replace(req.project_id,'10000000-0000-4000-a000-000000000099'),'GET',undefined,403);
  await usage(0);
  assert.deepEqual((await call('/v1/providers')).providers,['codex']);
  assert.equal((await call('/v1/models')).models.test,'fake-model');
  await call('/v1/jobs','POST','{',400);
  const a=await call('/v1/jobs','POST',req,202);
  const j=await terminal(a.job_id,'completed');
  assert.deepEqual(j.result.output_json,{score:1});
  const first=await usage(1);assert.equal(first.tokens.input_tokens,5);assert.equal(first.tokens.output_tokens,4);assert.equal(first.tokens.cached_input_tokens,null);
  assert.equal((await call('/v1/jobs','POST',req,200)).job_id,a.job_id);
  await call('/v1/jobs','POST',{...req,prompt:'changed'},409);
  const h=await call('/v1/jobs','POST',{...req,request_id:'hold',prompt:'hold'},202);
  await call('/v1/jobs','POST',{...req,request_id:'busy'},429);
  await waitCalls(2);
  await call('/v1/jobs/'+h.job_id+'/cancel','POST',undefined,200);
  await terminal(h.job_id,'cancelled');
  for(const [id,prompt,code] of [['rate','rate',429],['broken','broken',502]]){
    const x=await call('/v1/jobs','POST',{...req,request_id:id,prompt},202);
    const bad=await terminal(x.job_id,'failed');assert.equal(bad.error.http_status,code);assert.equal(bad.result,undefined);
  }
  const x=await call('/v1/jobs','POST',{...req,request_id:'timeout',prompt:'hold',timeout_seconds:1},202);
  await terminal(x.job_id,'timed_out');
  const final=await usage(5);assert.equal(final.counts.settled_calls,1);assert.equal(final.counts.indeterminate_calls,4);assert.equal(final.counts.active_calls,0);assert.equal(final.tokens.input_tokens,null);
  await call('/v1/jobs','POST',{...req,request_id:'over-cap'},429);assert.equal(calls(),5);
  await call('/v1/chat/completions','POST',{},404);
  await call('/v1/responses','POST',{},404);
  console.log('PASS T06 fake CLI HTTP lifecycle');
  console.log('JOB_ID='+a.job_id);
}
main().catch(e=>{console.error(e.message);process.exit(1)});
'''


def docker(*args, capture=False):
    return subprocess.run(["docker", *args], cwd=ROOT, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def wait(name):
    for _ in range(60):
        if subprocess.run(["docker", "exec", name, "/service", "probe"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return
        time.sleep(.5)
    raise RuntimeError("T06 readiness failed")


def run():
    with QuotaFixture() as fixture:
        fixture.verify_ledger()
        fixture.seed_gateway()
        gateway_smoke(fixture)


def gateway_smoke(fixture):
    if os.getenv("DOCKER_HOST"):
        raise SystemExit("Use the local Docker context for the isolated T06 smoke")
    key = "nusa-t06-" + uuid4().hex[:12]
    image, volume, name = key, key + "-state", key + "-gateway"
    docker("build", "-f", "docker/subscription-gateway.Dockerfile", "-t", image, ".")
    try:
        docker("volume", "create", volume, capture=True)
        with tempfile.TemporaryDirectory(prefix="nusa-t06-") as tmp:
            root = Path(tmp)
            root.chmod(0o755)
            for file, content, perm in (("codex", FAKE, 0o755), ("token", TOKEN+"\n", 0o644),
                                        ("smoke.js", JS, 0o644)):
                p = root / file
                p.write_text(content, encoding="utf-8", newline="\n")
                p.chmod(perm)
            fixture.start_broker(root / "token")
            docker("run", "-d", "--name", name, "--network", fixture.provider, "--read-only", "--init",
                   "--user", "65532:65532", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                   "--stop-timeout", "20", "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,mode=1777,size=128m",
                   "--mount", f"type=bind,source={root},target=/fixture,readonly",
                   "--mount", f"type=volume,source={volume},target=/gateway-private",
                   "-e", "PORT=1589", "-e", "NUSA_CODEX_ENABLED=1",
                   "-e", "NUSA_QUOTA_URL=http://broker:1587", "-e", "NUSA_CODEX_BINARY=/fixture/codex", "-e", "NUSA_GATEWAY_TOKEN_FILE=/fixture/token",
                   "-e", 'NUSA_CODEX_MODELS={"test":"fake-model"}', image, capture=True)
            wait(name)
            cfg = json.loads(docker("inspect", name, capture=True))[0]
            assert set(cfg["NetworkSettings"]["Networks"]) == {fixture.provider}
            assert json.loads(docker("network", "inspect", fixture.provider, capture=True))[0]["Internal"]
            assert not any(e.startswith(("PGPASSWORD=", "PGHOST=")) for e in cfg["Config"]["Env"])
            assert cfg["HostConfig"]["ReadonlyRootfs"] and not cfg["HostConfig"]["PortBindings"]
            assert cfg["Config"]["User"] == "65532:65532"
            out = docker("exec", name, "node", "/fixture/smoke.js", capture=True)
            print(out, end="")
            job = next(x.split("=",1)[1] for x in out.splitlines() if x.startswith("JOB_ID="))
            docker("restart", name, capture=True)
            wait(name)
            docker("exec", name, "node", "/fixture/smoke.js", "restart", job)
            docker("stop", fixture.broker, capture=True)
            docker("exec", name, "node", "/fixture/smoke.js", "outage")
    finally:
        for args in (("rm","-f",name),("volume","rm",volume),("image","rm",image)):
            subprocess.run(["docker",*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    print("PASS T06/T07 Docker acceptance (fake CLI, isolated internal network)")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    run()
