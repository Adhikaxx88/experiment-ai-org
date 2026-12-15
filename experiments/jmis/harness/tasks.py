import hashlib
import json
from graphlib import TopologicalSorter
from pathlib import Path

def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

def resolve(root, name):
    if not isinstance(name, str) or Path(name).is_absolute():
        raise ValueError("invalid task file")
    p = (root / name).resolve()
    if not p.is_relative_to(root.resolve()):
        raise ValueError("task file leaves its directory")
    return p

def load_workflow(root):
    import yaml
    cfg = yaml.safe_load(resolve(root, "workflow.yaml").read_text(encoding="utf-8"))
    if not isinstance(cfg, dict) or not 3 <= len(cfg["steps"]) <= 5:
        raise ValueError("expected three to five workflow steps")
    steps = {s["id"]: s for s in cfg["steps"]}
    if len(steps) != len(cfg["steps"]):
        raise ValueError("duplicate step ID")
    for s in steps.values():
        parents = s["depends_on"]
        if len(set(parents)) != len(parents) or not set(parents) <= steps.keys():
            raise ValueError("invalid dependencies")
    order = tuple(TopologicalSorter({k: s["depends_on"] for k, s in steps.items()}).static_order())
    if cfg["final_step"] != order[-1]:
        raise ValueError("final step must end the workflow")
    recs = {}
    for name in sorted({n for s in steps.values() for n in s["records"]}):
        p = resolve(root / "data", name)
        raw = p.read_text(encoding="utf-8")
        recs[name] = json.loads(raw) if p.suffix == ".json" else raw
    return cfg, steps, order, recs

def descendants(steps, order):
    result = {step: set() for step in order}
    for child in reversed(order):
        for parent in steps[child]["depends_on"]:
            result[parent].add(child)
            result[parent].update(result[child])
    return result
