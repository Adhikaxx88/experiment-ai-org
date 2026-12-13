"""Standalone evaluator process. Only pinned upstream scorer code is materialized."""
import argparse
import json
import math
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

from benchmarks.marble_adapter import REVISION
from benchmarks.adapter import fingerprint

FILES = ("marble/evaluator/evaluator.py", "marble/evaluator/evaluator_prompts.json",
         "marble/utils/json_utils.py", "marble/utils/logger.py", "scripts/run_benchmark.py")
WORLD = {"effectiveness_of_strategies", "progress_and_outcome", "interaction_dynamics"}
CODE = {"instruction_following", "executability", "consistency", "quality"}


def scores(data, fields):
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("incomplete native rubric")
    if any(type(v) is not int or not 1 <= v <= 5 for v in data.values()):
        raise ValueError("rating outside native rubric")


def evaluate(root, scenario, trace, judge):
    """judge(prompt) returns an authorized judge reply. No provider client is imported."""
    phase = ""
    responses = []
    errors = []

    def prompting(messages, **options):
        prompt = messages[0]["content"]
        try:
            reply, receipt = judge(prompt)
            if not receipt:
                raise ValueError("judge receipt missing")
            data = json.loads(reply)
            if phase in ("planning", "communication"):
                scores(data, {"rating"})
            elif phase == "coding":
                scores(data, CODE)
            elif phase == "bargaining":
                role = ("buyer", "seller")[len(responses) - world_start]
                scores(data[role], WORLD)
            responses.append({"phase": phase, "prompt": fingerprint(prompt), "receipt": receipt})
            return [SimpleNamespace(content=reply)]
        except Exception as exc:
            errors.append(type(exc).__name__ + ": " + str(exc))
            raise

    # The independent scorer only uses these types in annotations. Its inference
    # transport is supplied by the caller. No official agent or provider runs here.
    for name, member, value in (("marble.agent", "BaseAgent", object),
                                ("marble.environments", "BaseEnvironment", object),
                                ("marble.llms.model_prompting", "model_prompting", prompting)):
        stub = ModuleType(name)
        setattr(stub, member, value)
        sys.modules[name] = stub
    sys.path.insert(0, str(root))
    try:
        cls = runpy.run_path(str(root / FILES[0]))["Evaluator"]
        evaluator = cls({"evaluate_llm": "codex"})
        if not trace["rounds"] or not trace["result"] or not trace["goal"]:
            raise ValueError("incomplete trial evidence")
        for step in trace["rounds"]:
            phase = "planning"
            evaluator.evaluate_planning(step["summary"], step["profiles"], step["tasks"], step["results"])
            if step.get("communications"):
                phase = "communication"
                evaluator.evaluate_communication(trace["goal"], step["communications"])
        phase = scenario
        world_start = len(responses)
        if scenario == "coding":
            evaluator.evaluate_code_quality(trace["goal"], trace["result"])
        elif scenario == "bargaining":
            evaluator.evaluate_task_world(trace["goal"], trace["result"])
        else:
            raise ValueError("unknown scenario")
        if errors:
            raise ValueError(errors[0])
        metrics = evaluator.metrics
        usage = trace.get("token_usage")
        if usage is not None and (type(usage) is not int or usage < 0):
            raise ValueError("invalid usage")
        record = dict(iterations=trace["rounds"], planning_scores=metrics["planning_score"],
                      communication_scores=metrics["communication_score"], token_usage=usage,
                      code_quality=metrics["code_quality"], task_evaluation=metrics["task_evaluation"])
        native = runpy.run_path(str(root / FILES[-1]))["summarize"]([record], scenario)
        if not math.isfinite(native["task_score"]):
            raise ValueError("native task score unavailable")
        if usage is None:
            native["avg_token_usage"] = None
        return {"validity": "VALID", "native": native, "judge_evidence": responses}
    except Exception as exc:
        return {"validity": "INVALID", "native": None, "error": str(exc), "judge_evidence": responses}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    parser.add_argument("scenario", choices=("coding", "bargaining"))
    parser.add_argument("trace", type=Path)
    parser.add_argument("judge_transcript", type=Path)
    args = parser.parse_args()
    trace = json.loads(args.trace.read_text())
    transcript = json.loads(args.judge_transcript.read_text())

    def replay(prompt):
        item = transcript[fingerprint(prompt)]
        return item["reply"], item["receipt"]

    with tempfile.TemporaryDirectory(prefix="nusa-marble-evaluator-") as directory:
        root = Path(directory)
        for path in FILES:
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(["git", "-C", str(args.checkout), "show", REVISION + ":" + path]))
        report = evaluate(root, args.scenario, trace, replay)
    if report["validity"] == "VALID":
        report["validity"] = "UNVERIFIED_REPLAY"
    print(json.dumps(dict(report, mode="transcript_replay", revision=REVISION,
                          trace_digest=fingerprint(trace)), allow_nan=False))


if __name__ == "__main__":
    main()
