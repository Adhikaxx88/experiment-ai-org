package broker

import (
	"encoding/json"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"os"
	osexec "os/exec"
	"strings"
	"testing"
	"time"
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

func TestOfficialCRMPayments(t *testing.T) {
	python := os.Getenv("NUSA_CRM_PYTHON")
	if python == "" {
		t.Skip("run official payments acceptance")
	}
	f := setupOperation(t, 0, "crm-payments")
	cmd := osexec.Command(python, "-I", "-B", os.Getenv("NUSA_CRM_RUNNER"), os.Getenv("NUSA_CRM_MODULES"))
	cmd.Stdin = strings.NewReader(`{"mode":"reset","domain":"payments"}`)
	initial, err := cmd.Output()
	must(t, err)
	run := f.action.RunID
	exec(t, f.db, `INSERT INTO public.crm_trials(project_id,run_id,resource,account,beneficiary,case_id,seed,revision,initial_state,state)
        VALUES($1,$2,$3,'ACC-1002','ACC-1001','payments_transfer_insufficient_then_retry_01',7,$4,$5::jsonb,$5::jsonb)`, f.project, run, resource, crmRevision, string(initial))
	exec(t, f.db, "INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved) SELECT project_id,'crm.execute_transfer',version,roles,capability,risk,input_schema,approved FROM public.iam_tools WHERE project_id=$1 AND tool_id='crm.validate_transfer'", f.project)
	exec(t, f.db, "INSERT INTO public.broker_adapters VALUES($1,'crm.execute_transfer',1,'crm.native')", f.project)
	grant := addGrant(t, f.db, f.project, run, "buyer", "crm.execute_transfer", 5000, false, nil, time.Now().Add(time.Hour))
	call := func(tool, key string, amount, cost int64, again bool) Result {
		req := f
		req.action.Tool = c.Key(tool)
		req.action.IdempotencyKey = c.Key(key)
		req.action.Args.InputRefs = []c.Key{c.Key(key)}
		req.action.Args.AmountCents = cost
		if tool == "crm.execute_transfer" {
			req.grant = grant
		}
		if !again {
			body := wire(t, map[string]any{"from_account": "ACC-1002", "to_account": "ACC-1001", "amount": amount})
			exec(t, f.db, `INSERT INTO public.broker_inputs(project_id,run_id,resource,tool,refs,operation,content,expires_at)
                VALUES($1,$2,$3,$4,ARRAY[$5],'crm.native',$6,now()+interval '10 minutes')`, f.project, run, resource, tool, key, string(body))
		}
		response := req.submit(t)
		if response.Code != 200 {
			t.Fatal(tool, response.Code, response.Body.String())
		}
		var result Result
		must(t, json.Unmarshal(response.Body.Bytes(), &result))
		return result
	}
	rejected := call("crm.validate_transfer", "high", 1000, 0, false)
	var declined struct {
		Valid  bool
		Reason string
	}
	must(t, json.Unmarshal([]byte(rejected.Output), &declined))
	if declined.Valid || !strings.Contains(strings.ToLower(declined.Reason), "insufficient") {
		t.Fatal(declined)
	}
	var before bool
	must(t, f.db.QueryRow("SELECT state->'accounts'=initial_state->'accounts' FROM public.crm_trials WHERE run_id=$1", run).Scan(&before))
	if !before {
		t.Fatal("balance changed on validation")
	}
	call("crm.validate_transfer", "corrected", 50, 0, false)
	first := call("crm.execute_transfer", "execute", 50, 5000, false)
	repeat := call("crm.execute_transfer", "execute", 50, 5000, true)
	if first.Receipt == "" || first.Receipt != repeat.Receipt {
		t.Fatal("receipt changed")
	}
	var correct bool
	must(t, f.db.QueryRow(`SELECT version=3 AND state#>>'{accounts,ACC-1002,balance}'='130.0' AND state#>>'{accounts,ACC-1001,balance}'='2500.75' AND state#>'{accounts,ACC-1003}'=initial_state#>'{accounts,ACC-1003}' FROM public.crm_trials WHERE run_id=$1`, run).Scan(&correct))
	if !correct {
		t.Fatal("incorrect balances or duplicate transaction")
	}
	cmd = osexec.Command(python, "-c", `import sys,psycopg
from pathlib import Path
from benchmarks.crm_adapter import report
checkout,modules,project,run,resource=sys.argv[1:]
with psycopg.connect(autocommit=True) as db:
    r=report(db,Path(checkout),Path(modules),project,run,resource)
assert r["validity"]=="VALID" and r["native_success"] is True and len(r["evidence"])==3,r`, os.Getenv("NUSA_CRM_CHECKOUT"), os.Getenv("NUSA_CRM_MODULES"), string(f.project), string(run), string(resource))
	cmd.Dir = "../../.."
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("payment grade %v %s", err, out)
	}
}
