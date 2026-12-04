"""HTTP adapter for the pinned local T19 runtime."""

from http.server import HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.routes.t18_fixture import Handler as WebHandler, content
from kb.runtime_web import CASES, DB, RuntimeWeb


class Handler(WebHandler):
    prefix = "t19"

    def get_view(self, project, params):
        return self.fixture.project_view(project, params.get("q", [""])[0].strip(),
                                         runs_only=params.get("runs") == ["1"])

    def write(self, project, action, body):
        if action == ["runs"]:
            case = body.get("outcome")
            if case not in CASES:
                raise ValueError("Choose a runtime fixture case")
            return self.fixture.submit(project, content(body, "task"), case)
        return super().write(project, action, body)


if __name__ == "__main__":
    import psycopg

    with TemporaryDirectory(prefix="t19-browser-") as directory:
        with psycopg.connect(DB, autocommit=True) as db:
            Handler.fixture = RuntimeWeb(db, Path(directory))
            HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
