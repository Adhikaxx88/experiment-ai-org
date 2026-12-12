"""Private, opt-in HTTP bridge to Codex CLI using a dedicated ChatGPT login."""

import hmac
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BODY_LIMIT = 65_536
OUTPUT_LIMIT = 256_000
TOKEN = re.compile(r"[!-~]{32,256}", re.ASCII)


class Problem(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code


class CodexBridge:
    def __init__(self, codex_home, timeout=180, model=None):
        self.codex_home = str(codex_home)
        self.timeout = timeout
        self.model = model
        self.slots = threading.BoundedSemaphore(1)

    def complete(self, payload):
        if type(payload) is not dict or set(payload) - {"input"}:
            raise Problem(400, "invalid_request")
        prompt = payload.get("input")
        if not isinstance(prompt, str) or not prompt.strip():
            raise Problem(400, "input_required")
        try:
            prompt.encode("utf-8")
        except UnicodeError:
            raise Problem(400, "invalid_input") from None
        if not self.slots.acquire(blocking=False):
            raise Problem(429, "gateway_busy")
        try:
            response = self._run(prompt)
            return {"id": "resp_" + uuid.uuid4().hex, "status": "completed", "output_text": response}
        finally:
            self.slots.release()

    def _run(self, prompt):
        with tempfile.TemporaryDirectory(prefix="codex-bridge-") as tmp:
            cwd = Path(tmp)
            output = cwd / "final.txt"
            # Do not inherit API keys, provider routing URLs, shell overrides, or the bridge token.
            env = {
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "HOME": str(cwd),
                "CODEX_HOME": self.codex_home,
                "LANG": "C.UTF-8",
                "NO_COLOR": "1",
            }
            auth = ["-c", 'forced_login_method="chatgpt"', "-c", 'cli_auth_credentials_store="file"']
            try:
                login = subprocess.run(
                    ["codex", "login", *auth, "status"],
                    cwd=cwd, env=env, capture_output=True, timeout=5, check=False,
                )
            except (subprocess.TimeoutExpired, OSError):
                raise Problem(503, "codex_unavailable") from None
            if login.returncode or b"Logged in using ChatGPT" not in login.stdout + login.stderr:
                raise Problem(503, "codex_chatgpt_login_required")

            args = [
                "codex", "exec", *auth, "-c", 'model_provider="openai"',
                "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
                "-c", "agents.enabled=false", "-c", "mcp_servers={}",
                "--disable", "shell_tool", "--disable", "unified_exec",
                "--disable", "apps", "--disable", "hooks", "--disable", "plugins",
                "--disable", "view_image", "--disable", "request_permissions_tool",
                "--disable", "browser_use", "--disable", "in_app_browser",
                "--disable", "computer_use", "--disable", "code_mode_host",
                "--sandbox", "read-only", "--ignore-user-config", "--ignore-rules",
                "--ephemeral", "--skip-git-repo-check", "--color", "never",
                "--output-last-message", str(output),
            ]
            if self.model:
                args.extend(["--model", self.model])
            try:
                with subprocess.Popen(
                    [*args, "-"], cwd=cwd, env=env, start_new_session=True,
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                ) as child:
                    try:
                        child.communicate(input=prompt.encode("utf-8"), timeout=self.timeout)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        child.communicate()
                        raise Problem(504, "codex_timeout") from None
                    if child.returncode:
                        raise Problem(502, "codex_failed")
                with output.open("rb") as result:
                    data = result.read(OUTPUT_LIMIT + 1)
                if not data.strip() or len(data) > OUTPUT_LIMIT:
                    raise Problem(502, "invalid_codex_output")
                return data.decode("utf-8")
            except (OSError, UnicodeError):
                raise Problem(502, "codex_failed") from None


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, token, bridge):
        self.token = token
        self.bridge = bridge
        self.connections = threading.BoundedSemaphore(8)
        super().__init__(address, Handler)

    def process_request(self, request, address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.connections.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.connections.release()

    def handle_error(self, request, address):
        # Avoid leaking untrusted request data in a socket or serialization traceback.
        pass

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(10)
        return connection, address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        # No raw URL, request header, prompt, model result, or child output in logs.
        pass

    def send_json(self, status, body):
        data = json.dumps(body, ensure_ascii=True).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"status": "ok"})
        else:
            self.send_json(404, {"error": {"code": "not_found"}})

    def do_POST(self):
        try:
            if self.path != "/v1/responses":
                raise Problem(404, "not_found")
            given = self.headers.get("Authorization", "").encode("utf-8")
            expected = ("Bearer " + self.server.token).encode("ascii")
            if not hmac.compare_digest(given, expected):
                raise Problem(401, "unauthorized")
            if self.headers.get_content_type() != "application/json":
                raise Problem(415, "json_required")
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") or len(lengths) != 1:
                raise Problem(400, "invalid_length")
            if not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
                raise Problem(400, "invalid_length")
            length = int(lengths[0])
            if not 0 < length <= BODY_LIMIT:
                raise Problem(413, "body_size")
            try:
                data = self.rfile.read(length)
                if len(data) != length:
                    raise ValueError
                payload = json.loads(data)
            except (ValueError, RecursionError, TimeoutError):
                raise Problem(400, "invalid_json") from None
            self.send_json(200, self.server.bridge.complete(payload))
        except Problem as problem:
            self.send_json(problem.status, {"error": {"code": problem.code}})


def main():
    token_path = Path(os.environ.get("NUSA_CODEX_TOKEN_FILE", "/run/secrets/codex_bridge_token"))
    try:
        with token_path.open("r", encoding="ascii") as handle:
            secret = handle.read(259)
            if len(secret) > 258:
                raise ValueError
            token = secret.strip("\r\n")
        if not TOKEN.fullmatch(token):
            raise ValueError
        timeout = int(os.environ.get("NUSA_CODEX_TIMEOUT", "180"))
        if not 1 <= timeout <= 900:
            raise ValueError
    except (OSError, ValueError):
        raise SystemExit("Configure a bridge-only bearer token (32–256 printable ASCII characters) and a valid timeout.") from None
    bridge = CodexBridge(
        os.environ.get("CODEX_HOME", "/codex-home"),
        timeout,
        os.environ.get("NUSA_CODEX_MODEL"),
    )
    with Server(("0.0.0.0", 8788), token, bridge) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
