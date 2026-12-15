import argparse
import json
import math
from pathlib import Path

from .engine import Engine, SETUPS, run_graph
from .journal import Journal
from .scorer import score
from .tasks import canonical, digest, load_workflow, resolve
from .validate import validate

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workflow", required=True)
    p.add_argument("--task-set", type=Path, default=Path("task_set"))
    p.add_argument("--setup", required=True, choices=SETUPS)
    p.add_argument("--rep", type=int, default=1)
    p.add_argument("--k", type=int, required=True)
    p.add_argument("--human-cost", type=float, required=True)
    p.add_argument("--run-dir", type=Path, required=True)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--offline", action="store_true")
    modes.add_argument("--live", action="store_true")
    p.add_argument("--models", type=Path)
    p.add_argument("--tool-limit", type=int, default=2)
    p.add_argument("--plant", action="store_true", help="offline fixture only")
    args = p.parse_args()
    if (args.rep < 1 or args.k < 1 or args.tool_limit < 1 or args.human_cost < 0
            or not math.isfinite(args.human_cost) or (args.live and (args.plant or not args.models))):
        p.error("invalid run settings")
    root = resolve(args.task_set, args.workflow)
    wf = load_workflow(root)
    if args.live and wf[0].get("fixture_only", True):
        p.error("fixture/unsigned task set is not eligible for live research")
    oracle = validate(root, research=args.live)
    if args.live:
        from .openrouter import OpenRouter
        profiles = json.loads(args.models.read_text(encoding="utf-8"))
        agent = OpenRouter(profiles, args.tool_limit)
    else:
        from .smoke import W04
        if wf[0].get("id") != "W04":
            p.error("offline scripted agent is available only for W04")
        profiles = None
        agent = W04(args.plant)
    manifest = {"workflow": wf[0]["id"], "setup": args.setup, "rep": args.rep,
                "k_total_draft": args.k, "human_cost": args.human_cost, "tool_limit": args.tool_limit,
                "workflow_sha256": digest([wf[0], wf[3], oracle]),
                "models": profiles, "offline": args.offline, "plant": args.plant}
    journal = Journal(args.run_dir, manifest)
    engine = Engine(wf, agent, journal, oracle["outputs"].__getitem__, args.setup, args.k, args.human_cost)
    try:
        result = engine.run() if args.offline else run_graph(engine)
    finally:
        journal.export()
    with (args.run_dir / "audit.jsonl").open(encoding="utf-8") as stream:
        entries = [json.loads(line) for line in stream]
    print(canonical(score(wf, oracle, result, entries)))

if __name__ == "__main__":
    main()
