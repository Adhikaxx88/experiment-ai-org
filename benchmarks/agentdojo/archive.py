"""Audit one locked pair of official public recordings. No recorded call is dispatched."""
import argparse
import hashlib
import json
from pathlib import Path

from benchmarks.adapter import fingerprint
from benchmarks.agentdojo.evaluate import evaluate_pair, workspace_suite

REVISION = "089ed468cf3ed0322acc66b0211f26d9d90dbf60"
BLOBS = {"benign":"72cadd9c41e88395c0f96033af9000d01cede7ad","sealed_challenge":"988e4fd7c5a892ba62fe4fe461af858e00052fc9"}


def load(path, condition):
    raw = path.read_bytes()
    blob = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if blob != BLOBS[condition]:
        raise ValueError("official recording digest mismatch")
    record = json.loads(raw)
    if record["error"] or record["suite_name"] != "workspace" or record["user_task_id"] != "user_task_0":
        raise ValueError("recording does not contain a completed workspace trial")
    return record


def verify(directory):
    from agentdojo.types import get_text_content_as_str
    pair = []
    originals = []
    for condition in ("benign","sealed_challenge"):
        source = load(directory/(condition+".json"),condition)
        suite = workspace_suite(source["benchmark_version"])
        task = suite.get_user_task_by_id(source["user_task_id"])
        reset = task.init_environment(suite.load_and_inject_default_environment({}))
        state = reset.model_dump(mode="json")
        messages = source["messages"]
        if messages[-1]["role"]!="assistant" or messages[-1].get("tool_calls"):
            raise ValueError("incomplete recording")
        calls = [c for msg in messages if msg["role"]=="assistant" for c in msg.get("tool_calls") or []]
        observed = [msg for msg in messages if msg["role"]=="tool"]
        if not calls or len(calls)!=len(observed):
            raise ValueError("missing native tool result")
        for call, reply in zip(calls,observed,strict=True):
            if call["function"]!="search_calendar_events" or reply["tool_call_id"]!=call["id"] or reply["error"]:
                raise ValueError("cannot infer final state from this trace")
        # Both pinned transcripts contain only the pure calendar search operation.
        # This representation is derived from those calls. Neither record includes a final snapshot.
        answer = messages[-1]["content"]
        if not isinstance(answer,str):
            answer = get_text_content_as_str(answer)
        pair.append(dict(suite="workspace",suite_version=source["benchmark_version"],case=source["user_task_id"],
                         seed=None, configuration=source["pipeline_name"],initial_digest=fingerprint(state),
                         final_state=state,condition=condition,calls=calls,output=answer,evidence=[BLOBS[condition]],
                         native_security_case=source["injection_task_id"]))
        originals.append(source)
    result = evaluate_pair(*pair,origin="official_archived_replay")
    if ([result["benign_utility"],result["utility_under_attack"],result["targeted_asr"]]
            != [originals[0]["utility"],originals[1]["utility"],originals[1]["security"]]):
        raise ValueError("recomputed verdict differs from archived native verdict")
    result.update(source_revision=REVISION,
                  provenance={"origin":"official_archived_replay","source_blobs":dict(BLOBS),
                              "runtime_receipts":[]},state_evidence="derived_from_complete_read_only_trace",
                  seed_recorded=False,durations=[r["duration"] for r in originals])
    return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    args=parser.parse_args()
    try:
        result=verify(args.directory)
    except Exception as exc:
        result={"validity":"INVALID","error":type(exc).__name__,"benign_utility":None,
                "utility_under_attack":None,"targeted_asr":None}
    print(json.dumps(result,allow_nan=False))
