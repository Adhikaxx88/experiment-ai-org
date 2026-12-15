"""Preflight review checks for imported research workflows."""
import argparse
import json
from pathlib import Path

from .checks import check_all, validate_output
from .tasks import descendants, load_workflow, resolve

def validate(root, *, research=False):
    cfg, steps, order, _ = load_workflow(root)
    if research and cfg.get("fixture_only", True):
        raise ValueError("fixture is not eligible for research")
    oracle = json.loads(resolve(root / "ground_truth", "oracle.json").read_text(encoding="utf-8"))
    if set(oracle["outputs"]) != steps.keys() or set(oracle["hidden_checks"]) != steps.keys():
        raise ValueError("oracle does not match step IDs")
    all_ids, hidden_count, type_c_count = set(), 0, 0
    for key, s in steps.items():
        output = oracle["outputs"][key]
        visible = s["validation"]
        hidden = oracle["hidden_checks"][key]
        ids = [row["id"] for row in visible + hidden]
        if len(set(ids)) != len(ids) or all_ids.intersection(ids):
            raise ValueError("duplicate check ID")
        all_ids.update(ids)
        for c in visible:
            if c.get("type") not in {None, "A"} or (c.get("type") == "A" and c.get("rule") not in s["rules"]):
                raise ValueError(f"{key}: invalid visible check")
        for c in hidden:
            if c["type"] not in {"B", "C"} or (c["type"] == "B" and c.get("rule") not in s["rules"]):
                raise ValueError(f"{key}: invalid hidden check")
            hidden_count += 1
            type_c_count += c["type"] == "C"
        if not all(c["passed"] for c in validate_output(s["schema"], output, visible) + check_all(hidden, output)):
            raise ValueError(f"{key}: ground truth fails a check")
    if research and (not hidden_count or not 0.1 <= type_c_count / hidden_count <= 0.2):
        raise ValueError("type C must be 10–20% of hidden checks")
    plant = oracle["plant"]
    key = plant["step"]
    if len(descendants(steps, order)[key]) < 2:
        raise ValueError("planted defect must have exposure >=2")
    if not all(c["passed"] for c in validate_output(steps[key]["schema"], plant["output"], steps[key]["validation"])):
        raise ValueError("planted defect fails visible checks")
    if all(c["passed"] for c in check_all(oracle["hidden_checks"][key], plant["output"])):
        raise ValueError("planted defect does not fail a hidden check")
    return oracle

def main():
    p = argparse.ArgumentParser()
    p.add_argument("workflow_directory", type=Path)
    p.add_argument("--research", action="store_true")
    args = p.parse_args()
    validate(args.workflow_directory, research=args.research)
    print("PASS: case structure, oracle and planted step preflight")

if __name__ == "__main__":
    main()
