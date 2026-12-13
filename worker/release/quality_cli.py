"""Execute an operator-provisioned quality workflow through the private Runtime Broker."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
from uuid import UUID

from worker.evaluators.governed import ActionOutcome, quality_loop


def invoke(address, entry):
    headers = {**entry["versions"], "Content-Type": "application/json", "Nusa-Grant": entry["grant"],
               "Authorization": "Bearer " + os.environ[entry["assertion_env"]]}
    connection = http.client.HTTPConnection(address, timeout=75)
    try:
        connection.request("POST", "/internal/v1/actions", json.dumps(entry["action"]).encode(), headers)
        response = connection.getresponse()
        raw = response.read(300001)
        if response.status in (401, 403):
            return {"state": "DENY"}
        if response.status == 429:
            return {"state": "QUOTA_EXHAUSTED"}
        if len(raw) > 300000 or response.status not in (200, 202):
            return {"state": "NEEDS_REVIEW"}
        return json.loads(raw)
    finally:
        connection.close()


def run_quality_binding(directory: Path, tier: str, address: str):
    # Read immutable, operator-provisioned actions for each stage; later stages may
    # be provisioned after receipts arrive. Missing approval or binding holds release.
    current = {}
    def stage(name):
        path = directory / name
        if not path.is_file():
            return {"state": "WAITING_BINDING"}
        return invoke(address, json.loads(path.read_text()))

    def produce(level, attempt):
        current["attempt"] = f"{level}-{attempt}"
        result = stage(current["attempt"] + "-candidate.json")
        if result["state"] != "COMPLETED":
            return ActionOutcome(result["state"])
        if "output" not in result:
            return ActionOutcome("NEEDS_REVIEW")
        current["candidate"] = str(UUID(result["action_id"]))
        digest = hashlib.sha256(result["output"].encode()).hexdigest()
        return ActionOutcome("COMPLETED", UUID(result["receipt_id"]), digest)

    def verify(candidate):
        result = stage(current["attempt"] + "-verify.json")
        if result["state"] != "COMPLETED":
            return ActionOutcome(result["state"])
        if not result.get("output"):
            return ActionOutcome("NEEDS_REVIEW")
        evaluation = json.loads(result["output"])
        if evaluation["candidate"] != current["candidate"]:
            return ActionOutcome("NEEDS_REVIEW")
        return ActionOutcome("COMPLETED", UUID(result["receipt_id"]), evaluation["sha256"], evaluation["verdict"])

    def release(candidate, verification):
        result = stage(current["attempt"] + "-release.json")
        if result["state"] != "COMPLETED":
            return ActionOutcome(result["state"])
        return ActionOutcome("COMPLETED", UUID(result["receipt_id"]), result.get("output"))

    return quality_loop(tier, produce, verify, release)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--tier", choices=("small", "medium", "large"), required=True)
    args = parser.parse_args()
    result = run_quality_binding(args.bindings, args.tier, os.environ["BROKER_ADDRESS"])
    print(json.dumps({"state": result.state, "attempts": result.attempts,
                      "receipt": str(result.receipt) if result.receipt else None}))


if __name__ == "__main__":
    main()
