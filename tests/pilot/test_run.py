from contextlib import redirect_stderr
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmarks.pilot.runner import run


SAMPLE = {
    "instance_id": run.CASE,
    "repo": run.REPO,
    "base_commit": run.BASE,
    "problem_statement": "Fix a SymPy printing issue.",
    "patch": "GOLD",
    "test_patch": "GOLD TEST",
    "hints_text": "HINT",
}
PATCH = """diff --git a/sympy/core/basic.py b/sympy/core/basic.py
--- a/sympy/core/basic.py
+++ b/sympy/core/basic.py
@@ -1 +1 @@
-foo
+bar
"""


class RunnerTest(unittest.TestCase):
    def test_dataset_allowlist_and_projection(self):
        self.assertEqual(run.select_task([{"instance_id": "other"}, SAMPLE]), SAMPLE["problem_statement"])
        for rows in ([], [SAMPLE, SAMPLE], [dict(SAMPLE, repo="other")], [dict(SAMPLE, base_commit="0" * 40)]):
            with self.subTest(rows=rows), self.assertRaises(run.PilotError):
                run.select_task(rows)

    def test_wire_uses_only_the_issue_workspace_and_token(self):
        response = {"id": "fake123", "status": "completed", "output_text": PATCH}
        with patch("benchmarks.pilot.runner.run.build_opener") as build:
            build.return_value.open.return_value = BytesIO(json.dumps(response).encode())
            self.assertEqual(run.request_patch(run.ENDPOINT, "supertoken", run.select_task([SAMPLE]), "repo123"), PATCH)
            request, = build.return_value.open.call_args.args
            self.assertEqual(request.get_header("Authorization"), "Bearer supertoken")
            self.assertEqual(request.full_url, run.ENDPOINT)
            self.assertEqual(json.loads(request.data), {"input": SAMPLE["problem_statement"], "workspace_id": "repo123"})
            self.assertEqual(build.return_value.open.call_args.kwargs, {"timeout": 240})

    def test_malformed_or_failed_completion_is_not_a_patch(self):
        for response in (b"not JSON", b"[]", b'{"id":"bad","status":"failed","output_text":"bogus"}'):
            with self.subTest(response=response), patch("benchmarks.pilot.runner.run.build_opener") as build:
                build.return_value.open.return_value = BytesIO(response)
                with self.assertRaises(run.PilotError):
                    run.request_patch(run.ENDPOINT, "test", "fix", "repo123")

    def test_only_existing_core_sources_then_validate_git_patch(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            core = repo / "sympy/core"
            core.mkdir(parents=True)
            (core / "basic.py").write_text("foo\n")
            with patch("benchmarks.pilot.runner.run.git", side_effect=[b"1\t1\tsympy/core/basic.py\x00", b""]) as git:
                self.assertEqual(run.validate_patch(repo, PATCH), PATCH)
                self.assertEqual(git.call_args.args[1:], ("apply", "--check", "--index", "-"))
            for stats in (b"1\t1\t.sympy\x00", b"1\t1\tsympy/core/tests/test_basic.py\x00",
                          b"-\t-\tsympy/core/basic.py\x00", b"1\t1\tsympy/core/new.py\x00"):
                with self.subTest(stats=stats), patch("benchmarks.pilot.runner.run.git", return_value=stats):
                    with self.assertRaises(run.PilotError):
                        run.validate_patch(repo, PATCH)

    def test_predicts_official_format_and_does_not_overwrite(self):
        row = {"instance_id": run.CASE, "model_name_or_path": "nusagent-codex-pilot", "model_patch": PATCH}
        with TemporaryDirectory() as tmp, patch("benchmarks.pilot.runner.run.pilot", return_value=row), redirect_stderr(StringIO()):
            self.assertEqual(run.main(["--outputs", tmp]), 0)
            self.assertEqual(json.loads((Path(tmp) / "predictions.jsonl").read_text()), row)
            with self.assertRaises(SystemExit) as caught:
                run.main(["--outputs", tmp])
            self.assertEqual(caught.exception.code, 2)

    def test_failure_writes_error_and_no_prediction(self):
        with TemporaryDirectory() as tmp, patch("benchmarks.pilot.runner.run.pilot", side_effect=run.PilotError("invalid patch")), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as caught:
                run.main(["--outputs", tmp])
            self.assertEqual(caught.exception.code, 1)
            self.assertFalse((Path(tmp) / "predictions.jsonl").exists())
            self.assertEqual(json.loads((Path(tmp) / "errors.jsonl").read_text()), {
                "instance_id": run.CASE, "error": "invalid patch",
            })


if __name__ == "__main__":
    unittest.main()
