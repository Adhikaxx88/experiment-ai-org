package broker

import (
	"context"
	"encoding/json"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"net/http/httptest"
	"os"
	osexec "os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestHandbookSOP(t *testing.T) {
	python := os.Getenv("NUSA_HANDBOOK_PYTHON")
	if python == "" {
		t.Skip("requires disposable database and real local embedding model")
	}
	f := setupOperation(t, 0, "knowledge")
	var tenant, doc c.UUID
	must(t, f.db.QueryRow("SELECT tenant_id,gen_random_uuid() FROM public.iam_projects WHERE project_id=$1", f.project).Scan(&tenant, &doc))
	exec(t, f.db, "INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved) SELECT project_id,'kb.search',version,roles,capability,risk,input_schema,approved FROM public.iam_tools WHERE project_id=$1 AND tool_id='kb.put'", f.project)
	exec(t, f.db, "INSERT INTO public.broker_adapters VALUES($1,'kb.search',1,'kb.search')", f.project)
	readGrant := addGrant(t, f.db, f.project, f.action.RunID, "buyer", "kb.search", 100, false, nil, time.Now().Add(time.Hour))
	exec(t, f.db, `INSERT INTO public.broker_inputs(project_id,run_id,resource,tool,refs,operation,content,expires_at) VALUES($1,$2,$3,'kb.search',ARRAY['office-sop-search'],'kb.search','{"query":"employee onboarding policy","limit":3}',now()+interval '10 minutes')`, f.project, f.action.RunID, resource)
	edge := httptest.NewServer(f.handler)
	defer edge.Close()
	file := filepath.Join(t.TempDir(), "spec.json")
	spec := map[string]any{"run_id": f.action.RunID, "resource": resource, "tenant": tenant, "project": f.project, "actor": "buyer", "document_id": doc, "broker": strings.TrimPrefix(edge.URL, "http://"), "sop": "Crestwood_University_HR_SOP_v5.html", "expires_at": time.Now().Add(time.Hour).UTC().Format(time.RFC3339), "broker_binary": os.Getenv("NUSA_HANDBOOK_BROKER"), "binding": map[string]any{"action": f.action, "grant": f.grant, "assertion_env": "HB_TEST_ASSERTION", "versions": map[string]string{"Nusa-Agent-Version": "1", "Nusa-Tool-Version": "1", "Nusa-Model-Version": "1", "Nusa-Resource-Version": "1"}}}
	must(t, os.WriteFile(file, wire(t, spec), 0600))
	cmd := osexec.CommandContext(context.Background(), python, "-c", `import sys,json,psycopg
from pathlib import Path
from benchmarks.handbook.bundle import PUBLIC_HR,REVISION,snapshot,sop
from benchmarks.handbook.adapter import ingest_sop,retrieve_sop
from benchmarks.adapter import fingerprint
checkout,config,grant=sys.argv[1:]
files=snapshot(checkout,PUBLIC_HR)
s=json.loads(Path(config).read_text())
s["revision"]=REVISION
_,digest=sop(checkout,files,s["sop"])
key=fingerprint([REVISION,s["sop"],digest,s["document_id"],s["expires_at"]])
entry=s["binding"]; a=entry["action"]
a["args"]["input_refs"]=[key]; a["idempotency_key"]="handbook-ingest"
with psycopg.connect(autocommit=True) as db:
    receipt=ingest_sop(db,checkout,files,s)
assert receipt["source_checksum"]==digest
entry["grant"]=grant; a["tool"]="kb.search";a["idempotency_key"]="handbook-read";a["args"]["input_refs"]=["office-sop-search"]
response=retrieve_sop(s["broker"],entry,s["run_id"],s["resource"])
assert s["document_id"] in response["output"] and s["sop"] in response["output"]`, os.Getenv("HANDBOOK_CHECKOUT"), file, string(readGrant))
	cmd.Dir = "../../.."
	cmd.Env = append(os.Environ(), "HB_TEST_ASSERTION="+f.assertion)
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("SOP ingestion/readback %v %s", err, out)
	}
}

func TestHandbookOfficeDispatch(t *testing.T) {
	python := os.Getenv("NUSA_OFFICE_PYTHON")
	if python == "" {
		t.Skip("requires native office modules")
	}
	f := setupOperation(t, 0, "office.native")
	cmd := osexec.Command(python, "-c", `import sys,json
from benchmarks.handbook.bundle import initial,snapshot,PUBLIC_HR
print(json.dumps(initial(sys.argv[1],snapshot(sys.argv[1],PUBLIC_HR))))`, os.Getenv("HANDBOOK_CHECKOUT"))
	cmd.Dir = "../../.."
	raw, err := cmd.Output()
	must(t, err)
	exec(t, f.db, `INSERT INTO public.office_trials VALUES($1,$2,$3,'hr_crestwood_university_79786c46','374bc876ba008169e0dc30c1a751859d525cedc4',$4::jsonb,$4::jsonb,'{}')`, f.project, f.action.RunID, resource, string(raw))
	f.action.Args.InputRefs = []c.Key{"calendar-event"}
	exec(t, f.db, `INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,content,expires_at)
 VALUES($1,$2,'office.calendar.create',$3,ARRAY['calendar-event'],'office.native','{"summary":"Public sample acceptance","start":{"dateTime":"2026-04-21T15:00:00Z"},"end":{"dateTime":"2026-04-21T15:30:00Z"}}',now()+interval '10 minutes')`, f.project, f.action.RunID, resource)
	denied := f
	denied.grant = "20000000-0000-4000-a000-000000000099"
	if resp := denied.submit(t); resp.Code != 403 {
		t.Fatalf("invalid grant %v", resp.Code)
	}
	var receipt c.UUID
	for i := 0; i < 2; i++ {
		resp := f.submit(t)
		if resp.Code != 200 {
			t.Fatal(resp.Code, resp.Body.String())
		}
		var res Result
		must(t, json.Unmarshal(resp.Body.Bytes(), &res))
		if res.Receipt == "" || !strings.Contains(res.Output, "event_id") {
			t.Fatal(res)
		}
		if i == 1 && res.Receipt != receipt {
			t.Fatal("repeated effect")
		}
		receipt = res.Receipt
	}
	var ok bool
	must(t, f.db.QueryRow(`SELECT (SELECT count(*) FROM jsonb_object_keys(t.state#>'{google_calendar,events}'))=7
 AND (SELECT count(*) FROM jsonb_object_keys(t.initial_state#>'{google_calendar,events}'))=6
 AND (state-'google_calendar')=(initial_state-'google_calendar') AND (SELECT count(*) FROM public.office_actions WHERE run_id=t.run_id)=1
 FROM public.office_trials t WHERE run_id=$1`, f.action.RunID).Scan(&ok))
	if !ok {
		t.Fatal("unexpected office state")
	}
}
