"""Load public MARBLE instructions from immutable Git objects, scoped to a trial."""
import argparse
import json
import os
import re
import random
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from benchmarks.adapter import fingerprint, submit

REVISION = "eae9f15e5b9f1e808f8ff61800b129d5538c1b47"
CASES = ("coding-1", "bargaining-1")


def official_case(checkout, case_id):
    match = re.fullmatch(r"(coding|bargaining)-([1-9][0-9]*)", case_id)
    if not match:
        raise ValueError("invalid official case identifier")
    scenario, task_id = match.groups()
    path = f"multiagentbench/{scenario}/{scenario}_main.jsonl"
    raw = subprocess.check_output(["git", "-C", str(checkout), "show", REVISION + ":" + path])
    records = [row for line in raw.splitlines() if line.strip()
               for row in [json.loads(line)] if str(row["task_id"]) == task_id and row["scenario"] == scenario]
    if len(records) != 1:
        raise ValueError("official case missing or duplicated")
    return path, records[0]


@contextmanager
def reset_trial(checkout, case_id, seed):
    """Create fresh evaluator-side role state. Workers receive only their authorized profile."""
    _, official = official_case(checkout, case_id)
    with tempfile.TemporaryDirectory(prefix="nusa-marble-trial-") as temp:
        root = Path(temp)
        members = []
        for agent in official["agents"]:
            actor = agent["agent_id"]
            if not re.fullmatch(r"agent[0-9]+", actor) or actor in members:
                raise ValueError("invalid or repeated native agent identifier")
            profile = root / actor
            profile.mkdir(mode=0o700)
            (profile / "profile.json").write_text(json.dumps({"actor": actor, "profile": agent["profile"]}))
            members.append(actor)
        random.Random(seed).shuffle(members)
        yield root, members


def prepare(checkout, case_id, project, owner, seed, configuration, trial):
    path, official = official_case(checkout, case_id)
    domain = "coding" if official["scenario"] == "coding" else "business"
    goal = official["task"]["content"].strip()
    if not 0 < len(goal) <= 4096:
        raise ValueError("official instructions exceed the case contract")
    identity = dict(benchmark="MARBLE", revision=REVISION, case=case_id, configuration=configuration,
                    project=project, owner=owner, seed=seed, trial=trial, source=path)
    key = "marble-" + fingerprint(identity)
    case = dict(schema_version="1.0", case_id=key, goal=goal, domain=domain, owner=owner,
                risk="exploratory", scope={"project": project, "resources": [key]},
                input_refs=[], limits={"business_cents": 0, "max_requests": configuration["max_requests"]},
                success_criteria=["Complete the official task and submit the resulting artifact for independent evaluation."],
                evidence=["receipt", "read_back"])
    return identity, case


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    parser.add_argument("case", help="official case ID, e.g. bargaining-1")
    parser.add_argument("--project", required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--configuration", required=True, type=Path)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--trial", required=True, type=int)
    parser.add_argument("--api", required=True)
    args = parser.parse_args()
    config = json.loads(args.configuration.read_text())
    identity, case = prepare(args.checkout, args.case, args.project, args.owner, args.seed, config, args.trial)
    with reset_trial(args.checkout, args.case, args.seed) as (_, members):
        run_id = submit(args.api, os.environ["NUSA_BENCHMARK_SESSION"], case)
        print(json.dumps({"identity": identity, "case_id": case["case_id"], "run_id": run_id,
                          "agent_order": members}))


if __name__ == "__main__":
    main()
