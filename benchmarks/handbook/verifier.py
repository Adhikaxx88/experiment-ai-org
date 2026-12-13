"""Run the original per-task verifier without network or access to agent credentials."""
import json
import math
import os
from pathlib import Path
import subprocess

from benchmarks.handbook.bundle import verification_workspace


def score(result, reward):
    criteria = result["rubric_results"]
    if not criteria or len(criteria) != result["rubrics_total"]:
        raise ValueError("native rubric coverage mismatch")
    errors = [item.get("id") for item in criteria if "Traceback (most recent call last)" in str(item.get("feedback"))]
    if errors:
        return {"validity":"INVALID","native_reward":None,"strict_pass":None,"evaluator_errors":errors,
                "raw_native_result":result}
    if any(type(row.get("pass")) is not bool or type(row.get("score")) not in (int,float)
           or not math.isfinite(row["score"]) or not 0 <= row["score"] <= 1 for row in criteria):
        raise ValueError("invalid native grade")
    if not 0 <= reward <= 1 or reward != result["score"] or result["passed"] != all(row["pass"] for row in criteria):
        raise ValueError("native reward or strict pass mismatch")
    return {"validity":"VALID","native_reward":reward,"strict_pass":result["passed"],
            "evaluator_errors":[],"raw_native_result":result}


def verify(checkout, files, final_state, image):
    if not image.startswith("sha256:") or len(image)!=71:
        raise ValueError("use the verified local grader image ID")
    with verification_workspace(checkout,files,final_state) as root:
        args = ["docker","run","--rm","--network=none","--read-only","--cap-drop=ALL",
                "--security-opt=no-new-privileges","--pids-limit=64","--memory=768m","--cpus=1",
                "--user",f"{os.getuid()}:{os.getgid()}","--tmpfs","/tmp:rw,nosuid,nodev,size=96m"]
        for source,target,mode in (("workdir","/workdir","ro"),("initial_data","/initial_data","ro"),
                                   ("data","/data","ro"),("tests","/tests","rw"),("out","/logs/verifier","rw")):
            args += ["--volume",f"{root/source}:{target}:{mode}"]
        result_path = root/"tests/results.json"
        if result_path.exists():
            raise ValueError("bundle already contains a verifier result")
        try:
            subprocess.run([*args,image,"python","-I","-B","/tests/sop_verifier.py"],check=True,
                           timeout=180,stdout=subprocess.DEVNULL)
            return score(json.loads(result_path.read_text()),float((root/"out/reward.txt").read_text()))
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,TypeError) as exc:
            return {"validity":"INVALID","native_reward":None,"strict_pass":None,"evaluator_errors":[type(exc).__name__]}
