"""Exercise official cases against the running Go API in a disposable T04 database."""
import importlib.util
import os
from pathlib import Path
import sys

from benchmarks.adapter import submit
from benchmarks.marble_adapter import CASES, prepare


def main():
    if os.environ["PGHOST"] != "127.0.0.1":
        raise RuntimeError("expected private loopback test database")
    spec = importlib.util.spec_from_file_location("disposable_api", "services/internal/api/acceptance.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    if api.sql("SELECT marker FROM t04_test_cluster") != "t":
        raise RuntimeError("test cluster marker missing")
    with api.launch():
        api.call("admin", "POST", "project", 201, {"name": "marble-trial"})
        origin = f"http://127.0.0.1:{api.port}"
        for case_id in CASES:
            _, case = prepare(os.environ["MARBLE_CHECKOUT"], case_id, api.project, "owner-a", 7, {"max_requests": 8}, 1)
            api.validate(case, api.schemas["Case"])
            run = submit(origin, api.sessions["owner-a"], case)
            assert submit(origin, api.sessions["owner-a"], case) == run
            assert api.call("owner-a", "GET", "cases/" + case["case_id"]) == case
            api.call("outside", "GET", "runs/" + run, 403)
        assert api.sql("select count(*) from runs") == "2"


if __name__ == "__main__":
    main()
