package broker

import (
	"context"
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
