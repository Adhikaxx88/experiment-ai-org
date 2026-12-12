"""Single, non-security SWE-bench Verified smoke case through the Codex pilot."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4


DATASET = "princeton-nlp/SWE-bench_Verified"
DATASET_REVISION = "c104f840cc67f8b6eec6f759ebc8b2693d585d4a"
CASE = "sympy__sympy-20590"  # ordinary SymPy printing/memory-layout issue
REPO = "sympy/sympy"
BASE = "cffd4e0f86fefd4802349a9f9b19ed70934ea354"
ENDPOINT = "http://codex-endpoint:8788/v1/responses"
TOKEN = Path("/run/secrets/codex_pilot_token")
MAX_RESPONSE = 256 * 1024


class PilotError(Exception):
    """A short diagnostic safe to record without credentials or model output."""


def task_input():
    from datasets import load_dataset

    data = load_dataset(DATASET, split="test", revision=DATASET_REVISION)
    return select_task(data)


def select_task(rows):
    matches = [row for row in rows if row.get("instance_id") == CASE]
    if len(matches) != 1:
        raise PilotError("expected exactly one approved task in the pinned dataset")
    row = matches[0]
    if (row.get("repo"), row.get("base_commit")) != (REPO, BASE):
        raise PilotError("approved task repository or base commit mismatch")
    statement = row.get("problem_statement")
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 8192:
        raise PilotError("invalid problem statement")
    return statement  # Never transmit hints, gold patches or test patches.


def git(workspace, *args, input=None):
    try:
        return subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "-C", str(workspace), *args],
            input=input,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=180,
            check=True,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_CONFIG_SYSTEM": "/dev/null",
                "GIT_TERMINAL_PROMPT": "0",
            },
        ).stdout
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise PilotError(f"git {args[0]} failed") from None


def prepare(workspace):
    git(workspace, "init", "--quiet")
    git(workspace, "fetch", "--quiet", "--depth=1", "--no-tags", f"https://github.com/{REPO}.git", BASE)
    git(workspace, "checkout", "--quiet", "--detach", BASE)
    if git(workspace, "rev-parse", "HEAD").decode().strip() != BASE:
        raise PilotError("checkout revision mismatch")


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_patch(endpoint, token, statement, workspace_id):
    request = Request(
        endpoint,
        data=json.dumps({"input": statement, "workspace_id": workspace_id}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirects()).open(request, timeout=240) as response:
            data = response.read(MAX_RESPONSE + 1)
    except HTTPError as error:
        raise PilotError(f"Codex endpoint returned HTTP {error.code}") from None
    except (OSError, URLError):
        raise PilotError("Codex endpoint connection failed or timed out") from None
    if len(data) > MAX_RESPONSE:
        raise PilotError("Codex response exceeds size limit")
    try:
        result = json.loads(data)
    except (ValueError, UnicodeError):
        raise PilotError("Codex endpoint returned invalid JSON") from None
    if (
        not isinstance(result, dict)
        or result.get("status") != "completed"
        or not isinstance(result.get("id"), str)
        or not result["id"]
        or not isinstance(result.get("output_text"), str)
    ):
        raise PilotError("Codex endpoint did not return a completed response with text")
    return result["output_text"]


def validate_patch(workspace, text):
    if not text.startswith("diff --git ") or not text.strip() or "\x00" in text:
        raise PilotError("expected a plain Git unified diff")
    diff = (text.rstrip("\n") + "\n").encode()
    if re.search(rb"(?m)^(?:new file mode|deleted file mode|old mode|new mode|rename from|copy from) ", diff):
        raise PilotError("patch must not add, delete, rename or change file modes")
    stats = git(workspace, "apply", "--numstat", "-z", "-", input=diff)
    files = stats.split(b"\x00")[:-1]
    if not files:
        raise PilotError("patch changes no files")
    # This fixed case only needs ordinary changes to existing SymPy core source.
    for record in files:
        fields = record.split(b"\t")
        if len(fields) != 3 or not all(f.isdigit() for f in fields[:2]):
            raise PilotError("binary, rename or malformed diff not admitted")
        path = fields[2].decode("ascii", errors="replace")
        if not re.fullmatch(r"sympy/core/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.py", path):
            raise PilotError("patch outside approved SymPy core source")
        if "tests" in path.split("/") or Path(path).name.startswith("test_"):
            raise PilotError("patch must not modify evaluation tests")
        source = workspace / path
        if source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(workspace):
            raise PilotError("patch must only edit existing regular files")
    # No applying/running the patch here. The evaluator uses its own Docker sandbox.
    git(workspace, "apply", "--check", "--index", "-", input=diff)
    return diff.decode()


def pilot(args):
    token = TOKEN.read_text().strip()
    if not token:
        raise PilotError("pilot request token is empty")
    statement = task_input()
    workspace = (args.workspaces / uuid4().hex).resolve()
    workspace.mkdir(mode=0o755)
    try:
        prepare(workspace)
        patch = request_patch(args.endpoint, token, statement, workspace.name)
        return {
            "instance_id": CASE,
            "model_name_or_path": "nusagent-codex-pilot",
            "model_patch": validate_patch(workspace, patch),
        }
    finally:
        shutil.rmtree(workspace)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=os.environ.get("CODEX_PILOT_URL", ENDPOINT))
    parser.add_argument("--workspaces", type=Path, default=Path("/workspaces"))
    parser.add_argument("--outputs", type=Path, default=Path("/outputs"))
    args = parser.parse_args(argv)
    predictions = args.outputs / "predictions.jsonl"
    errors = args.outputs / "errors.jsonl"
    if predictions.exists() or errors.exists():
        parser.exit(2, "output already exists; use a fresh output directory\n")
    try:
        row = pilot(args)
        with predictions.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")
    except Exception as error:
        detail = str(error) if isinstance(error, PilotError) else type(error).__name__
        with errors.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps({"instance_id": CASE, "error": detail}) + "\n")
        parser.exit(1, f"benchmark generation failed: {detail}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
