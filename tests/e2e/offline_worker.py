"""Exercise only a fresh disposable offline Compose project; PostgreSQL observations are read-only."""
import json
from pathlib import Path
import subprocess
import tempfile
from uuid import UUID, uuid4

from playwright.sync_api import sync_playwright
from scripts.init_env import initialize
from scripts.init_t25 import initialize as bootstrap

ROOT=Path(__file__).resolve().parents[2]


def exercise():
    project="nusa-t25-"+uuid4().hex[:12]
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        (tmp/".env.example").write_bytes((ROOT/".env.example").read_bytes())
        initialize(tmp)
        config=tmp/"offline.env"
        bootstrap(config)
        fields={k:v.strip("'") for k,v in (line.split("=",1) for line in config.read_text().splitlines())}
        cmd=["docker","compose","-p",project,"--env-file",str(tmp/".env"),"--env-file",str(config)]
        for fname in ("compose.yaml","compose.broker.yaml","compose.offline-worker.yaml"):
            cmd+=["-f",fname]
        def compose(*args):
            return subprocess.check_output([*cmd,*args],cwd=ROOT,text=True).strip()
        def query(sql):
            return compose("exec","-T","postgres","psql","-XAtq","-U","litellm","-d","nusa","-v","ON_ERROR_STOP=1","-c",sql)
        try:
            compose("up","--build","--wait","--wait-timeout","420")
            cfg=json.loads(compose("config","--format","json"))
            assert set(cfg["services"]["worker"]["networks"])=={"dispatch"}
            assert set(cfg["services"]["worker-control"]["networks"])=={"dispatch","control_uplink"}
            # Probe both DNS names and addresses despite network namespaces.
            restricted={"api":1379,"postgres":5432,"subscription-gateway":1589,"sandbox-runner":1673,"web":3179}
            for name,port in restricted.items():
                cid=compose("ps","-q",name)
                networks=json.loads(subprocess.check_output(["docker","inspect","--format","{{json .NetworkSettings.Networks}}",cid],text=True))
                addresses=[n["IPAddress"] for n in networks.values() if n["IPAddress"]]
                assert addresses
                compose("exec","-T","worker","python","-c",
                        "import socket,sys\nfor addr in sys.argv[2:]:\n try: socket.create_connection((addr,int(sys.argv[1])),0.5)\n except OSError: continue\n raise SystemExit('worker reached restricted service')",
                        str(port),name,*addresses)
            with sync_playwright() as pw:
                browser=pw.chromium.launch()
                try:
                    def login(role):
                        page=browser.new_page()
                        page.set_default_timeout(65000)
                        page.goto("http://127.0.0.1:3179")
                        page.get_by_label("Access grant").fill(fields["NUSA_DEMO_"+role])
                        page.get_by_role("button",name="Sign in").click()
                        return page
                    for decision in ("Approve","Deny","Cancel"):
                        page=login("OWNER")
                        for label,value in (("Goal","Purchase 20 black chairs for USD 800 total"),("Domain pack","business"),
                                           ("Resource IDs","store.approved.simulation"),("File references","quote"),
                                           ("Success criteria","Verify quantity, color and cost"),("Business limit","80000")):
                            page.get_by_label(label).fill(value)
                        page.get_by_label("Risk").select_option("consequential")
                        page.get_by_text("Submit case").click()
                        page.get_by_text("WAITING_APPROVAL",exact=True).first.wait_for()
                        run=str(UUID(page.url.split("#")[1]))
                        action=str(UUID(query(f"SELECT action_id FROM public.approvals WHERE run_id='{run}'")))
                        def counts():
                            return query(f"SELECT (SELECT count(*) FROM public.receipts WHERE run_id='{run}')||','||(SELECT count(*) FROM public.broker_simulated_orders WHERE action_id='{action}')")
                        assert counts()=="0,0"
                        if decision=="Cancel":
                            page.get_by_role("button",name="Cancel run").click()
                        else:
                            if decision=="Approve":
                                compose("stop","-t","0","worker")
                            human=login("APPROVER")
                            human.get_by_text("Review →").click()
                            human.get_by_role("button",name=decision,exact=True).click()
                            human.get_by_text("APPROVED" if decision=="Approve" else "DENIED",exact=True).first.wait_for()
                            human.close()
                            if decision=="Approve":
                                assert counts()=="0,0"
                                compose("start","worker")
                        status={"Approve":"COMPLETED","Deny":"FAILED","Cancel":"CANCELLED"}[decision]
                        page.get_by_text(status,exact=True).first.wait_for()
                        assert counts()==("1,1" if decision=="Approve" else "0,0")
                        if decision=="Approve":
                            page.get_by_text("Inspect artifact").click()
                            with page.expect_download() as download:
                                page.get_by_text("Download JSON").click()
                            actual=json.loads(download.value.path().read_text())
                            assert (actual["amount_cents"],actual["quantity"],actual["status"])==(80000,20,"VERIFIED")
                            assert query(f"SELECT color||','||item FROM public.broker_simulated_orders WHERE action_id='{action}'")=="black,chair"
                        page.close()
                        print(decision,status,flush=True)
                finally:
                    browser.close()
        finally:
            compose("down","--volumes","--remove-orphans")


if __name__=="__main__":
    exercise()
