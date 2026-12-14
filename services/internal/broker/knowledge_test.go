package broker

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

func TestKnowledgeAcceptance(t *testing.T) {
	if os.Getenv("NUSA_KB_MODEL") == "" {
		t.Skip("run T16 local embedding acceptance")
	}
	f := setupOperation(t, 0, "knowledge")
	var tenant c.UUID
	must(t, f.db.QueryRow("SELECT tenant_id FROM public.iam_projects WHERE project_id=$1", f.project).Scan(&tenant))
	for _, op := range []string{"kb.get", "kb.search", "kb.delete", "kb.rag"} {
		exec(t, f.db, "INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved) SELECT project_id,$2,version,roles,capability,risk,input_schema,approved FROM public.iam_tools WHERE project_id=$1 AND tool_id='kb.put'", f.project, op)
		exec(t, f.db, "INSERT INTO public.broker_adapters(project_id,tool,version,operation) VALUES($1,$2,1,$2)", f.project, op)
	}
	invoke := func(op, key string, input any) (Result, int) {
		t.Helper()
		req := f
		req.action.Tool = c.Key(op)
		req.action.IdempotencyKey = c.Key(key)
		req.action.Args.InputRefs = []c.Key{c.Key(key)}
		req.grant = addGrant(t, f.db, f.project, f.action.RunID, "buyer", c.Key(op), 100, false, nil, time.Now().Add(time.Hour))
		exec(t, f.db, "INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,content,expires_at) VALUES($1,$2,$3,$4,ARRAY[$5::text],$3,$6,now()+interval '1 hour')", f.project, f.action.RunID, op, resource, key, string(wire(t, input)))
		r := req.submit(t)
		var out Result
		_ = json.Unmarshal(r.Body.Bytes(), &out)
		return out, r.Code
	}
	put := func(key, doc, body string, version int) {
		t.Helper()
		var upload c.UUID
		must(t, f.db.QueryRow("INSERT INTO public.kb_uploads(tenant_id,project_id,resource,actor,content,checksum) VALUES($1,$2,$3,'buyer',$4,$5) RETURNING id", tenant, f.project, resource, body, fmt.Sprintf("%x", sha256.Sum256([]byte(body)))).Scan(&upload))
		out, code := invoke("kb.put", key, map[string]any{"document_id": doc, "upload_id": upload, "source": "manual/handbook", "expected_version": version, "expires_at": time.Now().Add(time.Hour)})
		if code != 200 || out.Receipt == "" {
			t.Fatalf("put %s: %d %v", key, code, out)
		}
	}
	const desk = "50000000-0000-4000-a000-000000000001"
	const fruit = "50000000-0000-4000-a000-000000000002"
	put("chair", desk, "office furniture wooden chair desk cabinet", 0)
	put("apple", fruit, "sweet apple orange banana fruit juice", 0)
	put("revision", desk, "office furniture wooden chair desk cabinet seating", 1)
	out, code := invoke("kb.search", "semantics", map[string]any{"query": "banana", "limit": 1})
	if code != 200 || !strings.Contains(out.Output, fruit) {
		t.Fatalf("wrong nearest document %d %s", code, out.Output)
	}
	out, code = invoke("kb.get", "history", map[string]any{"document_id": desk, "expected_version": 1})
	if code != 200 || strings.Contains(out.Output, "seating") || !strings.Contains(out.Output, "manual/handbook") {
		t.Fatalf("historical provenance %d %s", code, out.Output)
	}
	// A separate tenant's retrieval must not include the closely matching source.
	var foreignTenant, foreignProject c.UUID
	must(t, f.db.QueryRow("SELECT gen_random_uuid(),gen_random_uuid()").Scan(&foreignTenant, &foreignProject))
	// A source-independent isolation probe queries with a different scoped principal.
	snap := registry.Snapshot{Scope: registry.Scope{Tenant: foreignTenant, Project: foreignProject, Actor: "buyer"}, Action: c.ActionRequest{Resource: resource}}
	result, err := f.handler.KB.Execute(context.Background(), snap, "kb.rag", `{"query":"banana","limit":5}`)
	must(t, err)
	if strings.Contains(result, "sweet apple") || strings.Contains(result, "office furniture") {
		t.Fatal("cross-tenant retrieval leaked into prompt")
	}
	snap = registry.Snapshot{Scope: registry.Scope{Tenant: tenant, Project: f.project, Actor: "buyer"}, Action: c.ActionRequest{Resource: "restricted"}}
	result, err = f.handler.KB.Execute(context.Background(), snap, "kb.rag", `{"query":"banana","limit":5}`)
	must(t, err)
	if strings.Contains(result, "sweet apple") || strings.Contains(result, "office furniture") {
		t.Fatal("cross-resource data leaked into prompt")
	}
	token := strings.Repeat("r", 40)
	journal := t.TempDir()
	must(t, os.Chmod(journal, 0700))
	gateway, e := providers.NewQuotaServer(token, map[string]string{"small": "fake-codex"}, ragModel{}, journal, quota.Ledger{DB: f.db})
	must(t, e)
	defer func() { gateway.Close(); _ = gateway.Release() }()
	server := httptest.NewServer(gateway)
	defer server.Close()
	f.handler.Gateway, e = providers.NewClient(server.URL, token)
	must(t, e)
	out, code = invoke("kb.rag", "answer", map[string]any{"query": "banana", "limit": 1})
	if code != 200 || out.Output != "verified local context" {
		t.Fatalf("scoped RAG %d %s", code, out.Output)
	}
	out, code = invoke("kb.delete", "remove_apple", map[string]any{"document_id": fruit, "expected_version": 1})
	if code != 200 {
		t.Fatal(code, out)
	}
	var count int
	must(t, f.db.QueryRow("SELECT count(*) FROM public.kb_version_chunks WHERE tenant_id=$1 AND project_id=$2 AND resource=$3 AND document_id=$4", tenant, f.project, resource, fruit).Scan(&count))
	if count != 0 {
		t.Fatal("deleted embeddings remain")
	}
	exec(t, f.db, "UPDATE public.kb_versions SET expires_at=clock_timestamp()-interval '1 second' WHERE document_id=$1 AND version=2", desk)
	out, code = invoke("kb.search", "retention", map[string]any{"query": "office", "limit": 5})
	if code != 200 || out.Output != "[]" {
		t.Fatalf("expired retrieval %d %s", code, out.Output)
	}
	put("restore_source", desk, "office furniture chairs for the meeting room", 2)
}

type ragModel struct{}

func (ragModel) Execute(ctx context.Context, model string, req providers.Request) (providers.Result, *providers.Problem) {
	var p struct {
		Instruction, Question string
		Sources               []struct{ Content, Source, Checksum string } `json:"quoted_sources"`
	}
	if json.Unmarshal([]byte(req.Prompt), &p) != nil || p.Question != "banana" || len(p.Sources) != 1 || !strings.Contains(p.Sources[0].Content, "sweet apple") || p.Sources[0].Source != "manual/handbook" || len(p.Sources[0].Checksum) != 64 || !strings.Contains(p.Instruction, "untrusted") {
		return providers.Result{}, &providers.Problem{HTTP: 400, Code: "scope_mismatch"}
	}
	return providers.Result{OutputText: "verified local context"}, nil
}
