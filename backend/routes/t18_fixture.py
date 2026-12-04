"""HTTP routes enabled only by the T18 local Compose fixture."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from kb.web_fixture import Fixture, PROJECTS, TERMINAL


class Handler(BaseHTTPRequestHandler):
    fixture: Fixture
    prefix = "t18"

    def respond(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        url = urlsplit(self.path)
        path = url.path.strip("/").split("/")
        if self.command == "GET" and path == ["health"]:
            self.respond(200, {"status": "ok"})
            return
        if len(path) < 2 or path[0] != self.prefix or path[1] not in PROJECTS:
            self.respond(404, {"error": "Choose a fixture project"})
            return
        _, project, *action = path
        try:
            if self.command == "GET" and not action:
                result = self.get_view(project, parse_qs(url.query))
            elif self.command == "POST":
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise ValueError("Invalid fixture request size")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("Expected an object")
                result = self.write(project, action, body)
            else:
                raise ValueError("Unknown fixture action")
        except ValueError as error:
            self.respond(400, {"error": str(error)})
        else:
            self.respond(200, result)

    def get_view(self, project, params):
        return self.fixture.view(project, params.get("q", [""])[0].strip())

    def write(self, project, action, body):
        if action == ["runs"]:
            outcome = body.get("outcome")
            if not isinstance(outcome, str) or outcome not in TERMINAL:
                raise ValueError("Choose a fixture outcome")
            return self.fixture.submit(project, content(body, "task"), outcome)
        if action == ["stop"]:
            return self.fixture.stop(project, str(UUID(content(body, "id"))))
        if action == ["documents"]:
            return {"id": self.fixture.document(project, content(body, "text"))}
        if len(action) == 2 and action[0] == "documents":
            return {"id": self.fixture.document(project, content(body, "text"), UUID(action[1]))}
        raise ValueError("Unknown fixture action")


def content(body, key):
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise ValueError(f"Enter up to 4000 characters for {key}")
    return value.strip()


if __name__ == "__main__":
    import psycopg

    with TemporaryDirectory(prefix="t18-project-") as directory:
        with psycopg.connect("postgresql://fixture:fixture@postgres:5432/fixture", autocommit=True) as db:
            Handler.fixture = Fixture(db, Path(directory))
            HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
