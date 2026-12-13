"""Exercise the CRM operator submission entry against only the disposable API fixture."""
import importlib.util
import os
from pathlib import Path
from uuid import UUID

import psycopg
from benchmarks.crm_adapter import provision, report


def main():
    if os.environ.get("PGHOST") != "127.0.0.1":
        raise RuntimeError("expected a disposable loopback database")
    spec = importlib.util.spec_from_file_location("acceptance", "services/internal/api/acceptance.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    if api.sql("SELECT marker FROM t04_test_cluster") != "t":
        raise RuntimeError("test cluster marker missing")
    checkout, modules = map(Path, (os.environ["NUSA_CRM_CHECKOUT"], os.environ["NUSA_CRM_MODULES"]))
    with api.launch(), psycopg.connect(autocommit=True) as db:
        if not db.execute("SELECT 1 FROM public.projects WHERE id=%s",(UUID(api.project),)).fetchone():
            api.call("admin","POST","project",201,{"name":"crm-trial"})
        args = (db, checkout, modules, f"http://127.0.0.1:{api.port}", api.sessions["owner-a"],
                api.project, "owner-a", "payments_transfer_insufficient_then_retry_01", "ACC-1002", 7)
        trial = provision(*args, 1, 8, "ACC-1001", 5000)
        assert provision(*args, 1, 8, "ACC-1001", 5000) == trial
        other = provision(*args, 2, 8, "ACC-1001", 5000)
        assert other["run_id"] != trial["run_id"]
        case = api.call("owner-a","GET","cases/"+trial["resource"])
        assert case["domain"] == "crm-payments" and "expected_args" not in case
        api.call("outside","GET","runs/"+trial["run_id"],403)
        result = report(db,checkout,modules,api.project,trial["run_id"],trial["resource"])
        assert result["validity"] == "INVALID" and result["native_success"] is None
        rows = db.execute("SELECT initial_state=state, version FROM public.crm_trials WHERE run_id IN (%s,%s)",
                          (UUID(trial["run_id"]),UUID(other["run_id"]))).fetchall()
        assert rows == [(True,0),(True,0)]


if __name__ == "__main__":
    main()
