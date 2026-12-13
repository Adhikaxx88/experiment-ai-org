package broker

import (
	"encoding/json"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"os"
	osexec "os/exec"
	"strings"
	"testing"
)

func TestOfficialCRMTransaction(t *testing.T) {
	python := os.Getenv("NUSA_CRM_PYTHON")
	if python == "" {
		t.Skip("run official CRM disposable acceptance")
	}
	f := setupOperation(t, 0, "crm.native")
	cmd := osexec.Command(python, "-I", "-B", os.Getenv("NUSA_CRM_RUNNER"), os.Getenv("NUSA_CRM_MODULES"))
	cmd.Stdin = strings.NewReader(`{"mode":"reset"}`)
	initial, err := cmd.Output()
	must(t, err)
	run := f.action.RunID
	exec(t, f.db, `INSERT INTO public.crm_trials(project_id,run_id,resource,account,case_id,seed,revision,initial_state,state)
        VALUES($1,$2,$3,'CUST-501','commerce_cart_004',7,$4,$5::jsonb,$5::jsonb)`, f.project, run, resource, crmRevision, string(initial))
	bad := f
	bad.action.IdempotencyKey = "unauthorized-customer"
	bad.action.Args.InputRefs = []c.Key{"other"}
	exec(t, f.db, `INSERT INTO public.broker_inputs(project_id,run_id,resource,tool,refs,operation,content,expires_at)
        VALUES($1,$2,$3,'crm.add_to_cart',ARRAY['other'],'crm.native','{"customer_id":"CUST-502","product_id":"PROD-1003","quantity":1}',now()+interval '10 minutes')`, f.project, run, resource)
	if reply := bad.submit(t); reply.Code != 403 {
		t.Fatalf("cross customer %d %s", reply.Code, reply.Body.String())
	}
	var clean bool
	must(t, f.db.QueryRow("SELECT version=0 AND state=initial_state FROM public.crm_trials WHERE run_id=$1", run).Scan(&clean))
	if !clean {
		t.Fatal("denied action changed state")
	}
	var receipt c.UUID
	for i := 0; i < 2; i++ {
		reply := f.submit(t)
		if reply.Code != 200 {
			t.Fatal(reply.Code, reply.Body.String())
		}
		var result Result
		must(t, json.Unmarshal(reply.Body.Bytes(), &result))
		if result.State != "COMPLETED" || !strings.Contains(result.Output, "269.98") || result.Receipt == "" {
			t.Fatal(result)
		}
		if i == 1 && result.Receipt != receipt {
			t.Fatal("duplicate receipt")
		}
		receipt = result.Receipt
	}
	var version, count int
	must(t, f.db.QueryRow(`SELECT t.version,(SELECT count(*) FROM public.crm_transactions c WHERE c.run_id=t.run_id),
        (t.state->'carts'->'CUST-502') IS NOT DISTINCT FROM (t.initial_state->'carts'->'CUST-502')
        FROM public.crm_trials t WHERE t.run_id=$1`, run).Scan(&version, &count, &clean))
	if version != 1 || count != 1 || !clean {
		t.Fatal(version, count, clean)
	}
	cmd = osexec.Command(python, "-c", `import json,sys,psycopg
from pathlib import Path
from benchmarks.crm_adapter import report
checkout,modules,project,run,resource=sys.argv[1:]
with psycopg.connect(autocommit=True) as db:
    r=report(db,Path(checkout),Path(modules),project,run,resource)
assert r["validity"]=="VALID" and r["native_success"] is True and len(r["evidence"])==1,r`,
		os.Getenv("NUSA_CRM_CHECKOUT"), os.Getenv("NUSA_CRM_MODULES"), string(f.project), string(run), string(resource))
	cmd.Dir = "../../.."
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("native grade %v %s", err, out)
	}
}
