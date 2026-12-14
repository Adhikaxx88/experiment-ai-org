package broker

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"net/http"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestOfflineRunControl(t *testing.T) {
	nonce := os.Getenv("NUSA_T10_TEST_NONCE")
	if nonce == "" {
		t.Skip("requires disposable PostgreSQL")
	}
	db, err := sql.Open("postgres", "sslmode=disable")
	must(t, err)
	defer db.Close()
	var marker string
	must(t, db.QueryRow("SELECT nonce FROM public.t07_test_cluster").Scan(&marker))
	if len(nonce) < 24 || marker != nonce {
		t.Fatal("invalid disposable database")
	}
	var project, tenant c.UUID
	must(t, db.QueryRow("SELECT gen_random_uuid(),gen_random_uuid()").Scan(&project, &tenant))
	key := func() string {
		v := make([]byte, 32)
		_, err := rand.Read(v)
		must(t, err)
		return hex.EncodeToString(v)
	}
	cfg := offlineRuntime{Project: project, Tenant: tenant, Token: key(), Seed: key()}
	dir := t.TempDir()
	must(t, os.Chmod(dir, 0700))
	t.Setenv("NUSA_ARTIFACT_DIR", dir)
	path, err := filepath.Abs("../../../policies/procurement-sim-v1.yaml")
	must(t, err)
	if supplied := os.Getenv("NUSA_T25_TEST_POLICY"); supplied != "" {
		path = supplied
	}
	t.Setenv("NUSA_BROKER_POLICY_FILE", path)
	t.Setenv("NUSA_CODEX_MODELS", `{"small":"fake-codex"}`)
	t.Setenv("NUSA_OFFLINE_CONFIG", string(wire(t, cfg)))
	t.Setenv("NUSA_OFFLINE_PROJECT", string(project))
	s, err := Open(db, "", "")
	must(t, err)
	defer s.Evidence.Close()
	roles := []string{"owner", "worker", "approver"}
	var grants []map[string]any
	keys := map[string]string{}
	for _, role := range roles {
		actor := "owner"
		if role == "worker" {
			actor = "offline-worker"
		}
		keys[role] = key()
		digest := sha256.Sum256([]byte(keys[role]))
		grants = append(grants, map[string]any{"project": project, "actor": actor, "role": role, "sha256": hex.EncodeToString(digest[:])})
	}
	t.Setenv("NUSA_API_GRANTS", string(wire(t, grants)))
	h, err := api.New(db, s.Evidence, func(context.Context) bool { return true })
	must(t, err)
	call := func(handler http.Handler, path, token string, body []byte, headers map[string]string, code int) []byte {
		r := request(handler, "POST", path, token, body, headers)
		if r.Code != code {
			t.Fatalf("%s: got %d want %d: %s", path, r.Code, code, r.Body.String())
		}
		return r.Body.Bytes()
	}
	tokens := map[string]string{}
	for _, role := range roles {
		var sess struct{ Token string }
		must(t, json.Unmarshal(call(h, "/api/v1/session", keys[role], nil, nil, 201), &sess))
		tokens[role] = sess.Token
	}
	brief := c.Case{SchemaVersion: "1.0", CaseID: "office", Goal: offlineGoal, Domain: "business", Owner: "owner", Risk: c.RiskConsequential, Scope: c.Scope{Project: project, Resources: []c.Key{offlineResource}}, InputRefs: []c.Key{"quote"}, Limits: c.Limits{BusinessCents: 80000, MaxRequests: 10}, SuccessCriteria: []c.Text{"verify purchased chairs"}, Evidence: []c.Key{"receipt"}}
	var created struct {
		Run c.UUID `json:"run_id"`
	}
	must(t, json.Unmarshal(call(h, "/api/v1/runs", tokens["owner"], wire(t, brief), map[string]string{"Idempotency-Key": "office"}, 202), &created))
	var lease struct {
		Run        c.UUID `json:"run_id"`
		Generation int64
	}
	must(t, json.Unmarshal(call(h, "/api/v1/claims", tokens["worker"], nil, nil, 200), &lease))
	if lease.Run != created.Run || lease.Generation != 1 {
		t.Fatal("bad first claim")
	}
	call(h, "/api/v1/claims", tokens["worker"], nil, nil, 409)
	step := func(gen int64, expected c.UUID) Result {
		t.Helper()
		v, e := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: gen, Expected: expected})
		must(t, e)
		return v
	}
	if _, err = s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 2}); err == nil {
		t.Fatal("accepted stale generation")
	}
	first := step(1, "")
	if first.State != "WAITING_APPROVAL" || first.Action == "" {
		t.Fatal(first)
	}
	if again := step(1, ""); again != first {
		t.Fatal("lost HOLD reply changed action")
	}
	f := fixture{db: db, api: h, owner: tokens["approver"], action: c.ActionRequest{RunID: lease.Run}}
	f.expectCounts(t, 0, 0)
	f.approve(t, first.Action)
	// Let the real clock expire this run lease. Neither the test nor an operator
	// rewrites a run, approval, or generation to simulate the takeover.
	var until time.Time
	must(t, db.QueryRow("SELECT expires_at FROM public.run_leases WHERE run_id=$1", lease.Run).Scan(&until))
	time.Sleep(time.Until(until) + 100*time.Millisecond)
	var takeover struct{ Generation int64 }
	must(t, json.Unmarshal(call(h, "/api/v1/claims", tokens["worker"], nil, nil, 200), &takeover))
	if takeover.Generation != 2 {
		t.Fatal("missing generation increment")
	}
	if _, e := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1, Expected: first.Action}); e == nil {
		t.Fatal("old consumer executed after takeover")
	}
	f.expectCounts(t, 0, 0)
	if res := step(2, first.Action); res.State != "COMPLETED" {
		t.Fatal(res)
	}
	f.expectCounts(t, 1, 1)
	if res := step(2, first.Action); res.State != "COMPLETED" {
		t.Fatal(res)
	}
	f.expectCounts(t, 1, 1)
	observed, e := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 99, Observe: true, Expected: first.Action})
	must(t, e)
	if observed.State != "COMPLETED" || observed.Action != first.Action || observed.Receipt == "" {
		t.Fatal("missing authoritative receipt", observed)
	}
}
