"""Deterministic offline grading; only this/operator module opens hidden checks."""
from .checks import check_all
from .tasks import descendants

def score(workflow, oracle, result, entries):
    cfg, steps, order, _ = workflow
    hidden = oracle["hidden_checks"]
    by_step = {}
    for step in order:
        checks = [c for c in steps[step]["validation"] if c.get("type") == "A"] + hidden[step]
        by_step[step] = [
            {**r, "type": c["type"]} for c, r in zip(checks, check_all(checks, result["outputs"][step]), strict=True)
        ]
    final = cfg["final_step"]
    failure_steps = [s for s in order if any(not c["passed"] and c["type"] != "C" for c in by_step[s])]
    first = failure_steps[0] if failure_steps else None
    costs = [c["cost"] for e in entries if e["kind"] == "agent_call"
             for c in e.get("calls", []) if c.get("cost") is not None]
    humans = [e["human_cost"] for e in entries if e["kind"] == "exception"]
    return {
        "reliable_without_c": all(c["passed"] for c in by_step[final] if c["type"] != "C"),
        "reliable_with_c": all(c["passed"] for s in order for c in by_step[s] if s == final or c["type"] == "C"),
        "checks_by_step": by_step, "roles": result["roles"], "first_finalized_defective_step": first,
        "failed_descendants_not_causal": len(descendants(steps, order)[first] & set(failure_steps)) if first else 0,
        "provider_cost_usd": sum(costs) if costs else None, "assumed_human_cost_usd": sum(humans),
        "exceptions": len(humans),
    }
