package knowledge

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	_ "github.com/lib/pq"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync/atomic"
	"testing"
)

// Called after the T16 Broker test has produced authoritative upload and action evidence.
func TestScopedIndexLifecycle(t *testing.T) {
	if os.Getenv("NUSA_T26_INDEX_TEST") != "1" {
		t.Skip("requires disposable T16 acceptance corpus")
	}
	db, err := sql.Open("postgres", "sslmode=disable")
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	ctx := context.Background()
	var nonce string
	if err = db.QueryRow("SELECT nonce FROM public.t07_test_cluster").Scan(&nonce); err != nil || len(nonce) < 24 || nonce != os.Getenv("NUSA_T10_TEST_NONCE") {
		t.Fatal("fixture marker missing")
	}
	var tenant, project, doc c.UUID
	var resource c.Key
	var version int
	if err = db.QueryRow("SELECT tenant_id,project_id,resource,document_id,current_version FROM public.kb_documents WHERE document_id='50000000-0000-4000-a000-000000000001'").Scan(&tenant, &project, &resource, &doc, &version); err != nil {
		t.Fatal(err)
	}
	cfg, _ := json.Marshal(map[string]any{"tenant": tenant, "project": project, "resource": resource})
	remote, err := NewOpenRouter(string(cfg))
	if err != nil {
		t.Fatal(err)
	}
	var calls atomic.Int32
	var fail atomic.Bool
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		if fail.Load() {
			w.WriteHeader(503)
			return
		}
		v := make([]float64, Width)
		v[0] = 1
		json.NewEncoder(w).Encode(v)
	})
	remote.socketClient = &http.Client{Transport: fakeTransport(func(r *http.Request) (*http.Response, error) {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w.Result(), nil
	})}
	local, err := Load(os.Getenv("NUSA_KB_MODEL"), os.Getenv("NUSA_KB_MODEL_SHA256"))
	if err != nil {
		t.Fatal(err)
	}
	s := Store{DB: db, Model: local, Remote: remote}
	if _, err = s.Index(ctx, "switch", "remote"); err == nil {
		t.Fatal("accepted incomplete index")
	}
	fail.Store(true)
	if _, err = s.Index(ctx, "stage", "remote"); err == nil {
		t.Fatal("accepted unavailable provider")
	}
	fail.Store(false)
	n, err := s.Index(ctx, "stage", "remote")
	if err != nil || n != 1 {
		t.Fatal("stage", n, err)
	}
	if _, err = s.Index(ctx, "switch", "remote"); err != nil {
		t.Fatal(err)
	}
	snap := registry.Snapshot{Scope: registry.Scope{Tenant: tenant, Project: project, Actor: "buyer"}, Action: c.ActionRequest{Resource: resource}}
	out, err := s.Execute(ctx, snap, "kb.search", `{"query":"kursi ruang rapat","limit":1}`)
	if err != nil || !strings.Contains(out, string(doc)) {
		t.Fatal("remote index search", err)
	}
	before := calls.Load()
	other := snap
	other.Scope.Project = tenant
	if out, err = s.Execute(ctx, other, "kb.search", `{"query":"chair","limit":1}`); err != nil || out != "[]" || calls.Load() != before {
		t.Fatal("cross-project exposure")
	}
	if _, err = s.Index(ctx, "switch", "local"); err != nil {
		t.Fatal(err)
	}
	if out, err = s.Execute(ctx, snap, "kb.search", `{"query":"chair","limit":1}`); err != nil || !strings.Contains(out, string(doc)) || calls.Load() != before {
		t.Fatal("local rollback failed")
	}
	// Move only this disposable scope to the quota boundary.
	if _, err = db.ExecContext(ctx, `UPDATE public.kb_embedding_usage SET requests=99
		WHERE tenant_id=$1 AND project_id=$2 AND resource=$3 AND utc_day=(clock_timestamp() AT TIME ZONE 'UTC')::date`, tenant, project, resource); err != nil {
		t.Fatal(err)
	}
	callsBeforeQuota := calls.Load()
	if _, err = s.remoteEmbedding(ctx, "final permitted query"); err != nil {
		t.Fatal(err)
	}
	if _, err = s.remoteEmbedding(ctx, "over quota"); err == nil || calls.Load() != callsBeforeQuota+1 {
		t.Fatal("provider called past quota or valid request refused")
	}
	if _, err = s.Execute(ctx, snap, "kb.delete", fmt.Sprintf(`{"document_id":%q,"expected_version":%d}`, doc, version)); err != nil {
		t.Fatal(err)
	}
	if err = db.QueryRow("SELECT count(*) FROM public.kb_embedding_vectors WHERE document_id=$1", doc).Scan(&n); err != nil || n != 0 {
		t.Fatal("deleted remote embeddings survived")
	}
}
