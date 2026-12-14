"""Generate credentials for a fresh, disposable offline Compose project exactly once."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
from uuid import uuid4


def initialize(path):
    project,tenant=str(uuid4()),str(uuid4())
    keys={role:secrets.token_hex(32) for role in ("owner","approver","worker")}
    token=secrets.token_hex(32)
    grants=[dict(project=project,actor="offline-worker" if role=="worker" else "owner",role=role,
                 sha256=hashlib.sha256(key.encode()).hexdigest()) for role,key in keys.items()]
    config=dict(Project=project,Tenant=tenant,Seed=secrets.token_hex(32),Token=token)
    fields=dict(NUSA_OFFLINE_PROJECT=project,NUSA_API_GRANTS=json.dumps(grants,separators=(",",":")),
                NUSA_OFFLINE_CONFIG=json.dumps(config,separators=(",",":")),NUSA_WORKER_GRANT=keys["worker"],
                NUSA_OFFLINE_TOKEN=token,NUSA_DEMO_OWNER=keys["owner"],NUSA_DEMO_APPROVER=keys["approver"],
                NUSA_BROKER_POLICY_PATH="./policies/procurement-sim-v1.yaml",NUSA_CODEX_MODELS='{"small":"fake-codex"}')
    with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w") as f:
        for key,value in fields.items():
            f.write(f"{key}='{value}'\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    initialize(parser.parse_args().path)
