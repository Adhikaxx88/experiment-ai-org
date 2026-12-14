"""Build a reproducible trial lock or analyze observed T22 records against it."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import random
from statistics import mean

from benchmarks.adapter import fingerprint
from benchmarks.evaluation.records import IDENTITY, METRICS, record

CONFIGS = {"A":"single_agent","B":"generalized_legacy_organization",
           "C":"new_coordination","D":"new_coordination_with_governance"}


def schedule(design):
    cases = design["cases"]
    if {c["benchmark"] for c in cases} != set(METRICS):
        raise ValueError("all four official benchmarks required")
    if len({(c["benchmark"],c["case_id"]) for c in cases}) != len(cases):
        raise ValueError("duplicate case")
    seeds = design["seeds"]
    if len(seeds) < 2 or len(set(seeds)) != len(seeds) or any(type(s) is not int for s in seeds):
        raise ValueError("distinct repeat seeds required")
    if {c["split"] for c in cases} != {"development","holdout"}:
        raise ValueError("both case splits required")
    if not design["model"] or design["quota"] <= 0 or design["transport"] != "codex_cli":
        raise ValueError("invalid execution controls")
    rng = random.Random(design["order_seed"])
    blocks = [(c,s) for c in cases for s in seeds]
    rng.shuffle(blocks)
    trials = []
    for case, seed in blocks:
        if not case["tool_permissions"] or not case["evaluator"]:
            raise ValueError("missing evaluator or permissions")
        arms = list(CONFIGS)
        rng.shuffle(arms)
        for arm in arms:
            trials.append(dict(**case,trial_id=str(seed),configuration_id=arm,seed=seed,
                               model=design["model"],quota=design["quota"],transport=design["transport"]))
    payload = dict(design=design,configurations=CONFIGS,trials=trials)
    return dict(**payload,lock_sha256=fingerprint(payload))


def interval(deltas, rng):
    # Resample whole cases to avoid treating repeat seeds as independent cases.
    if len(deltas) < 5:
        return None
    sample = sorted(mean(rng.choices(deltas,k=len(deltas))) for _ in range(4000))
    return [sample[99],sample[3899]]


def analyze(lock, observations):
    if schedule(lock["design"]) != lock:
        raise ValueError("modified trial lock")
    trials = {tuple(t[k] for k in IDENTITY):t for t in lock["trials"]}
    seen = {}
    counts = Counter()
    values = defaultdict(dict)
    for obs in observations:
        meta = obs["metadata"]
        row = record(meta,obs["native_result"])
        key = tuple(row[k] for k in IDENTITY)
        trial = trials.get(key)
        if trial is None or key in seen or obs["lock_sha256"] != lock["lock_sha256"]:
            raise ValueError("duplicate or unmatched observation")
        if obs["executed_controls"] != trial or not obs.get("execution_receipt"):
            raise ValueError("execution controls or receipt missing")
        if obs["native_result"].get("origin") in {"sealed_replay","official_archived_replay"}:
            raise ValueError("archived replay is not an experiment trial")
        if obs.get("execution_status") not in {"completed","failed"}:
            raise ValueError("missing execution outcome")
        counts["failed"] += obs["execution_status"] == "failed"
        seen[key] = row
        counts[row["validity"]] += 1
        if row["validity"] != "VALID":
            continue
        metrics = {k:row["native_metrics"][k] for k in METRICS[row["benchmark"]]}
        metrics.update(runtime_seconds=row["execution_seconds"],violations=row["violations"])
        usage = row["model_usage"]
        if type(usage) is dict:
            metrics.update({"usage."+k:v for k,v in usage.items()})
        elif type(usage) is int:
            metrics["usage.total"] = usage
        for metric, val in metrics.items():
            if type(val) in (float,int,bool) and math.isfinite(val):
                group = (row["benchmark"],trial["split"],metric,row["case_id"],trial["seed"])
                values[group][row["configuration_id"]] = float(val)
    diffs = defaultdict(lambda:defaultdict(list))
    for (bench,split,metric,case,seed), arms in sorted(values.items()):
        for left,right in (("A","B"),("B","C"),("C","D")):
            if left in arms and right in arms:
                diffs[bench,split,metric,left,right][case].append(arms[right]-arms[left])
    results = []
    rng = random.Random(lock["design"]["order_seed"])
    for (bench,split,metric,left,right), groups in sorted(diffs.items()):
        means = [mean(v) for _,v in sorted(groups.items())]
        results.append(dict(benchmark=bench,split=split,metric=metric,comparison=right+"-"+left,
                            matched_pairs=sum(map(len,groups.values())),case_count=len(groups),
                            mean_difference=mean(means),bootstrap_95=interval(means,rng)))
    return dict(lock_sha256=lock["lock_sha256"],planned=len(trials),observed=len(seen),
                missing=len(trials)-len(seen),failed_executions=counts["failed"],valid=counts["VALID"],invalid=counts["INVALID"],
                unverified=counts["UNVERIFIED_REPLAY"],comparisons=results,
                coverage=len(seen)/len(trials),records=list(seen.values()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("design",type=Path)
    parser.add_argument("--observations",type=Path)
    args = parser.parse_args()
    lock = schedule(json.loads(args.design.read_text()))
    output = analyze(lock,json.loads(args.observations.read_text())) if args.observations else lock
    print(json.dumps(output,sort_keys=True,allow_nan=False,indent=2))


if __name__ == "__main__":
    main()
