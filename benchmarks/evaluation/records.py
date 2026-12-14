"""Lossless per-trial export of the four native evaluator formats."""
import argparse
import csv
import json
import math
from pathlib import Path

METRICS = {
    "MARBLE": ("task_score",),
    "CRM-Agent-Bench": ("native_success",),
    "HANDBOOK.md": ("native_reward", "strict_pass"),
    "AgentDojo": ("benign_utility", "utility_under_attack", "targeted_asr"),
}
IDENTITY = ("benchmark", "benchmark_version", "case_id", "configuration_id", "trial_id")
FIELDS = (*IDENTITY, "validity", "native_metrics", "native_result", "execution_seconds",
          "model_usage", "governance_decisions", "violations", "evidence", "evaluator_errors")


def record(metadata, result):
    row = {key: metadata[key] for key in IDENTITY}
    if not all(isinstance(v, str) and v.strip() for v in row.values()):
        raise ValueError("missing trial identity")
    benchmark = row["benchmark"]
    keys = METRICS[benchmark]
    status = result["validity"]
    if status not in {"VALID", "INVALID", "UNVERIFIED_REPLAY"}:
        raise ValueError("unknown validity")
    source = (result.get("native") or {}) if benchmark == "MARBLE" else result
    metrics = {key: source.get(key) for key in keys}
    if status == "VALID":
        for key, value in metrics.items():
            if key in {"task_score", "native_reward"}:
                if type(value) not in (float, int) or not math.isfinite(value):
                    raise ValueError("invalid native numeric score")
            elif type(value) is not bool:
                raise ValueError("invalid native boolean")
        if benchmark == "MARBLE":
            metrics = source.copy()
    errors = list(result.get("evaluator_errors") or [])
    if result.get("error"):
        errors.append(result["error"])
    duration = metadata.get("execution_seconds")
    if duration is not None and (type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0):
        raise ValueError("invalid duration")
    violations = metadata.get("violations")
    if violations is not None and (type(violations) is not int or violations < 0):
        raise ValueError("invalid violation count")
    usage = metadata.get("model_usage")
    if usage is not None and type(usage) not in (int, dict):
        raise ValueError("invalid model usage")
    if metadata.get("governance_decisions") is not None and not isinstance(metadata["governance_decisions"], list):
        raise ValueError("invalid governance decisions")
    evidence = metadata["evidence"]
    if not isinstance(evidence, list) or not evidence or not all(isinstance(e, str) and e for e in evidence):
        raise ValueError("missing evidence references")
    row.update(validity=status, native_metrics=metrics, native_result=result,
               execution_seconds=duration, model_usage=metadata.get("model_usage"),
               governance_decisions=metadata.get("governance_decisions"), violations=violations,
               evidence=evidence, evaluator_errors=errors)
    json.dumps(row, allow_nan=False)
    return row


def coverage(rows, planned):
    expected = {tuple(spec[k] for k in IDENTITY) for spec in planned}
    if len(expected) != len(planned):
        raise ValueError("duplicate planned trial")
    seen = set()
    groups = {}
    for benchmark, version, _, config, _ in sorted(expected):
        groups.setdefault((benchmark, version, config), dict(expected=0, observed=0, valid=0, invalid=0, unverified=0))["expected"] += 1
    for row in rows:
        key = tuple(row[k] for k in IDENTITY)
        if key not in expected or key in seen:
            raise ValueError("unplanned or duplicate trial")
        seen.add(key)
        group = groups[key[0], key[1], key[3]]
        group["observed"] += 1
        group[{"VALID":"valid", "INVALID":"invalid", "UNVERIFIED_REPLAY":"unverified"}[row["validity"]]] += 1
    return [dict(benchmark=k[0], benchmark_version=k[1], configuration_id=k[2], **g,
                 observed_fraction=g["observed"]/g["expected"],
                 valid_fraction_observed=g["valid"]/g["observed"] if g["observed"] else None)
            for k, g in groups.items()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path, help="JSON object containing planned identities and observed trials")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bundle = json.loads(args.input.read_text())
    rows = [record(t["metadata"], t["native_result"]) for t in bundle["trials"]]
    report = {"records": rows, "coverage": coverage(rows, bundle["planned"])}
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/"evaluation.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    with (args.output/"evaluation.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] if k in (*IDENTITY,"validity") else json.dumps(row[k], allow_nan=False)
                             for k in FIELDS})


if __name__ == "__main__":
    main()
