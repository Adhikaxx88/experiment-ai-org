"""Offline tests: no subscription, Docker, or real Codex process."""

import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from benchmarks.pilot.bridge import server


class BridgeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bridge = server.CodexBridge(self.root / "auth", self.root, timeout=1)

    def assert_problem(self, status, code, call, *args):
        with self.assertRaises(server.Problem) as failure:
            call(*args)
        self.assertEqual((status, code), (failure.exception.status, failure.exception.code))

    def test_request_is_text_only_and_never_queues_another_request(self):
        with patch.object(self.bridge, "_run", return_value="ok") as run:
            for body in ([], {}, {"input": " ","model": "unexpected"}, {"input": 1}, {"input": "\ud800"}):
                with self.assertRaises(server.Problem):
                    self.bridge.complete(body)
            run.assert_not_called()
            self.assertTrue(self.bridge.slots.acquire(blocking=False))
            self.assert_problem(429, "pilot_busy", self.bridge.complete, {"input": "hello"})
            self.bridge.slots.release()
            first = self.bridge.complete({"input": "hello"})
            second = self.bridge.complete({"input": "world"})
            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(first["output_text"], "ok")
            self.assertEqual([x.args for x in run.call_args_list], [("hello",), ("world",)])

    def test_workspace_limits_following_symlinks_and_requires_diff(self):
        work = self.root / "example_1"
        work.mkdir()
        outside = self.root / "outside.py"
        outside.write_text("SECRET_MARKER")
        (work / "link.py").symlink_to(outside)
        (work / "symlink-dir").symlink_to(self.root)
        (work / ".env").write_text("HIDDEN_MARKER")
        (work / "credential.py").write_text("CREDENTIAL_MARKER")
        (work / "huge.py").write_text("x" * (server.SOURCE_FILE_LIMIT + 1))
        (work / "test_dummy.py").write_text("TEST_MARKER")
        (work / "mod.py").write_text("#" * 19_000 + "\nVERSION = 1")
        (self.root / "linked").symlink_to(work)
        good = "diff --git a/mod.py b/mod.py\n"
        with patch.object(self.bridge, "_run", side_effect=["NO_PATCH", good]) as run:
            self.assert_problem(400, "invalid_workspace_id", self.bridge.complete,
                                {"input": "please", "workspace_id": "../example_1"})
            self.assert_problem(404, "workspace_not_found", self.bridge.complete,
                                {"input": "please", "workspace_id": "linked"})
            body = {"input": "fix mod", "workspace_id": "example_1"}
            self.assert_problem(422, "no_patch", self.bridge.complete, body)
            self.assertEqual(self.bridge.complete(body)["output_text"], good)
            prompt = run.call_args.args[0]
            self.assertIn("VERSION = 1", prompt)
            for marker in ("SECRET_MARKER", "HIDDEN_MARKER", "CREDENTIAL_MARKER", "TEST_MARKER", "huge.py"):
                self.assertNotIn(marker, prompt)

    @patch("benchmarks.pilot.bridge.server.subprocess.Popen")
    @patch("benchmarks.pilot.bridge.server.subprocess.run")
    def test_refuses_non_chatgpt_saved_login(self, login, start):
        login.return_value = subprocess.CompletedProcess([], 0, b"", b"Logged in using an API key")
        self.assert_problem(503, "codex_chatgpt_login_required", self.bridge._run, "hello")
        start.assert_not_called()

    @patch("benchmarks.pilot.bridge.server.subprocess.Popen")
    @patch("benchmarks.pilot.bridge.server.subprocess.run")
    def test_cli_has_no_keys_no_workspace_tools_and_fresh_directory(self, login, start):
        login.return_value = subprocess.CompletedProcess([], 0, b"", b"Logged in using ChatGPT")
        child = MagicMock()
        child.returncode = 0
        start.return_value.__enter__.return_value = child

        def final(*, input, timeout):
            self.assertEqual(input, b"hello")
            self.assertEqual(timeout, 1)
            args = start.call_args.args[0]
            env = start.call_args.kwargs["env"]
            self.assertEqual(set(env), {"PATH", "HOME", "LANG", "CODEX_HOME", "NO_COLOR"})
            self.assertIn("--ephemeral", args)
            self.assertIn("--ignore-user-config", args)
            self.assertIn('forced_login_method="chatgpt"', args)
            self.assertIn("shell_tool", args)
            self.assertIn("unified_exec", args)
            self.assertTrue(start.call_args.kwargs["start_new_session"])
            Path(args[args.index("--output-last-message") + 1]).write_text("ok")
        child.communicate.side_effect = final
        self.assertEqual(self.bridge._run("hello"), "ok")
        first_dir = start.call_args.kwargs["cwd"]
        self.assertFalse(first_dir.exists())
        self.assertEqual(self.bridge._run("hello"), "ok")
        self.assertNotEqual(first_dir, start.call_args.kwargs["cwd"])

    @patch("benchmarks.pilot.bridge.server.os.killpg")
    @patch("benchmarks.pilot.bridge.server.subprocess.Popen")
    @patch("benchmarks.pilot.bridge.server.subprocess.run")
    def test_kills_process_group_on_deadline(self, login, start, kill):
        login.return_value = subprocess.CompletedProcess([], 0, b"Logged in using ChatGPT", b"")
        child = MagicMock()
        child.pid = 123
        start.return_value.__enter__.return_value = child
        child.communicate.side_effect = [subprocess.TimeoutExpired("codex", 1), (None, None)]
        self.assert_problem(504, "codex_timeout", self.bridge._run, "hello")
        kill.assert_called_once_with(123, server.signal.SIGKILL)
        self.assertEqual(child.communicate.call_count, 2)


class HTTPTests(unittest.TestCase):
    def request(self, data, *, bearer=None, length=None):
        token = "p" * 32
        headers = [
            "POST /v1/responses HTTP/1.0",
            "Content-Type: application/json",
            f"Content-Length: {len(data) if length is None else length}",
        ]
        if bearer is not None:
            headers.append("Authorization: Bearer " + bearer)
        fake = MagicMock()
        fake.makefile.return_value = io.BytesIO(("\r\n".join(headers) + "\r\n\r\n").encode() + data)
        bridge = MagicMock()
        bridge.complete.return_value = {"id": "resp_fixture", "status": "completed", "output_text": "ok"}
        server.Handler(fake, ("127.0.0.1", 1234), SimpleNamespace(token=token, bridge=bridge))
        wire = b"".join(c.args[0] for c in fake.sendall.call_args_list)
        return int(wire.split()[1]), json.loads(wire.split(b"\r\n\r\n", 1)[1]), bridge

    def test_auth_and_payload_limits(self):
        for data, token, length, status, code in (
            (b'{"input":"a"}', None, None, 401, "unauthorized"),
            (b'{"input":"a"}', "bad", None, 401, "unauthorized"),
            (b'{}', "p" * 32, 65_537, 413, "body_size"),
            (b'{', "p" * 32, None, 400, "invalid_json"),
        ):
            res, payload, bridge = self.request(data, bearer=token, length=length)
            self.assertEqual((res, payload["error"]["code"]), (status, code))
            bridge.complete.assert_not_called()
        res, payload, bridge = self.request(b'{"input":"hello"}', bearer="p" * 32)
        self.assertEqual((res, payload["output_text"]), (200, "ok"))
        bridge.complete.assert_called_once_with({"input": "hello"})


if __name__ == "__main__":
    unittest.main()
