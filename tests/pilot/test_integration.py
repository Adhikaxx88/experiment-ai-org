"""Offline round trip: runner HTTP client → gateway → valid Git diff."""

import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


service = load("pilot_service", "benchmarks/pilot/bridge/server.py")
runner = load("pilot_runner", "benchmarks/pilot/runner/run.py")


class RoundTrip(unittest.TestCase):
    def test_runner_uses_authenticated_endpoint_and_emits_prediction(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            entries = directory / "workspaces"
            entries.mkdir()
            outputs = directory / "outputs"
            outputs.mkdir()
            token = directory / "token"
            token.write_text("x" * 32)
            bridge = service.CodexBridge(directory / "unused-codex-home", entries)

            def prepare(workspace):
                runner.git(workspace, "init", "--quiet")
                source = workspace / "sympy/core/basic.py"
                source.parent.mkdir(parents=True)
                source.write_text("answer = 41\n")
                runner.git(workspace, "add", ".")

            stub_patch = (
                "diff --git a/sympy/core/basic.py b/sympy/core/basic.py\n"
                "--- a/sympy/core/basic.py\n"
                "+++ b/sympy/core/basic.py\n"
                "@@ -1 +1 @@\n-answer = 41\n+answer = 42\n"
            )
            with service.Server(("127.0.0.1", 0), "x" * 32, bridge) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = f"http://127.0.0.1:{server.server_port}/v1/responses"
                    with (
                        patch.object(bridge, "_run", return_value=stub_patch) as invoke,
                        patch.object(runner, "TOKEN", token),
                        patch.object(runner, "task_input", return_value="Fix answer in sympy/core/basic.py"),
                        patch.object(runner, "prepare", side_effect=prepare),
                    ):
                        self.assertEqual(runner.main([
                            "--endpoint", url,
                            "--workspaces", str(entries),
                            "--outputs", str(outputs),
                        ]), 0)
                    result = json.loads((outputs / "predictions.jsonl").read_text())
                    self.assertEqual(result["instance_id"], runner.CASE)
                    self.assertEqual(result["model_patch"], stub_patch)
                    self.assertIn("answer = 41", invoke.call_args.args[0])
                    self.assertEqual(list(entries.iterdir()), [])
                finally:
                    server.shutdown()
                    thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
