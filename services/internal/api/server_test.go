package api

import (
	"context"
	"crypto/rand"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
)

func TestSessionAndLimits(t *testing.T) {
	t.Setenv("NUSA_API_GRANTS", "[{}]")
	if _, err := New(nil, nil, nil); err == nil {
		t.Fatal("invalid grants accepted")
	}
	key := make([]byte, 32)
	rand.Read(key)
	token := hex.EncodeToString(key)
	config, _ := json.Marshal([]grant{{"10000000-0000-4000-a000-000000000001", "person", "owner", digest(token)}})
	t.Setenv("NUSA_API_GRANTS", string(config))
	h, err := New(nil, nil, func(context.Context) bool { return false })
	if err != nil {
		t.Fatal(err)
	}
	check := func(method, path, auth string, status int) string {
		t.Helper()
		w := httptest.NewRecorder()
		r := httptest.NewRequest(method, path, nil)
		r.Header.Set("Authorization", "Bearer "+auth)
		h.ServeHTTP(w, r)
		if w.Code != status || strings.Contains(w.Body.String(), token) {
			t.Fatal("unexpected status or leaked credential", w.Code)
		}
		return w.Body.String()
	}
	check("GET", "/health", "", 200)
	check("GET", "/ready", "", 503)
	check("GET", "/t18/runs", "", 404)
	path := "/api/v1/session"
	check("POST", path, "bad", 401)
	var res struct{ Token string }
	if err = json.Unmarshal([]byte(check("POST", path, token, 201)), &res); err != nil {
		t.Fatal(err)
	}
	check("DELETE", path, token, 401)
	check("DELETE", path, res.Token, 204)
	check("DELETE", path, res.Token, 401)
	s := &server{sessions: map[string]session{"old": {until: time.Now().Add(-time.Second)}}}
	if s.active(&request{token: "old"}) {
		t.Fatal("expired session")
	}
	s.minute = time.Now().Unix() / 60
	s.counts = map[string]int{}
	if !s.allow("a", 1) || s.allow("a", 1) || !s.allow("b", 1) {
		t.Fatal("bucket isolation")
	}
	w := httptest.NewRecorder()
	fail(w, httptest.NewRequest("GET", "/", nil), limited)
	if w.Code != 429 || w.Header().Get("Retry-After") == "" {
		t.Fatal("missing rate limit")
	}
}

func TestClosedBodies(t *testing.T) {
	for _, raw := range []string{`{"name":"one","name":"two"}`, `{"Name":"x"}`, `{"name":null}`, `{"name":"x","other":1}`, `[]`, `{"name":"\u0000"}`} {
		if _, err := (&request{raw: []byte(raw)}).field("name", "Text"); err == nil {
			t.Fatal(raw)
		}
	}
}

// Seed a synthetic decision through the real T02/T03 interfaces, never
// through a HTTP fixture endpoint. Only invoked by the disposable PG test.
func TestMockBoundary(t *testing.T) {
	if os.Getenv("NUSA_T04_PHASE") == "" {
		t.Skip("use check.sh")
	}
	if os.Getenv("PGHOST") != "127.0.0.1" || os.Getenv("PGDATABASE") != "nusa" || os.Getenv("PGUSER") != "nusa" {
		t.Fatal("unsafe database")
	}
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	db, err := sql.Open("postgres", "sslmode=disable")
	must(err)
	defer db.Close()
	var ok bool
	must(db.QueryRow("SELECT marker FROM public.t04_test_cluster").Scan(&ok))
	if !ok {
		t.Fatal("marker")
	}
	ctx := t.Context()
	s := store.Store{DB: db}
	project := c.UUID("10000000-0000-4000-a000-000000000001")
	run := c.UUID(os.Getenv("NUSA_T04_RUN"))
	if os.Getenv("NUSA_T04_PHASE") == "result" {
		audit, err := evidence.Open(db)
		must(err)
		defer audit.Close()
		p := evidence.Principal{Project: project, Actor: "buyer"}
		a := evidence.Action{Run: run, ID: c.UUID(os.Getenv("NUSA_T04_ACTION"))}
		receipt := c.UUID("60000000-0000-4000-a000-000000000001")
		must(audit.Start(ctx, p, a))
		must(audit.Receipt(ctx, p, a, receipt, "ACK"))
		must(audit.Outcome(ctx, p, a, receipt, evidence.ReadBack{Status: "VERIFIED", Source: "read_back", RecordID: receipt, Quantity: 20, AmountCents: 80000}))
		current, err := s.Run(ctx, project, run)
		must(err)
		must(s.Transition(ctx, project, run, current.StateVersion, c.RunStatusCompleted))
		return
	}
	raw, err := os.ReadFile("../../../tests/t02/records.json")
	must(err)
	var records map[string]object
	must(json.Unmarshal(raw, &records))
	wire := func(k string) []byte { v, err := json.Marshal(records[k]); must(err); return v }
	var task c.UUID
	must(db.QueryRow("SELECT gen_random_uuid()").Scan(&task))
	records["Task"]["task_id"] = task
	records["ActionRequest"]["task_id"] = task
	records["Task"]["run_id"] = run
	records["ActionRequest"]["run_id"] = run
	must(s.AddTask(ctx, project, wire("Task")))
	id, err := s.Request(ctx, store.Principal{Project: project, Actor: "buyer"}, wire("ActionRequest"))
	must(err)
	records["Decision"]["action_id"] = id
	must(s.Decide(ctx, project, run, wire("Decision")))
}

func TestUnavailableAndThrottle(t *testing.T) {
	db, err := sql.Open("postgres", "sslmode=disable")
	if err != nil {
		t.Fatal(err)
	}
	db.Close()
	token := strings.Repeat("a", 64)
	config, _ := json.Marshal([]grant{{"10000000-0000-4000-a000-000000000001", "person", "owner", digest(token)}})
	t.Setenv("NUSA_API_GRANTS", string(config))
	h, err := New(db, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	send := func(path, auth string) *httptest.ResponseRecorder {
		req := httptest.NewRequest("POST", path, nil)
		req.Header.Set("Authorization", "Bearer "+auth)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		return w
	}
	var session struct{ Token string }
	login := send("/api/v1/session", token)
	if err = json.Unmarshal(login.Body.Bytes(), &session); err != nil {
		t.Fatal(err)
	}
	w := send("/api/v1/runs/10000000-0000-4000-a000-000000000001/cancel", session.Token)
	if w.Code != 503 || !strings.Contains(w.Body.String(), "UNAVAILABLE") || strings.Contains(w.Body.String(), "closed") {
		t.Fatal("database error leaked")
	}
	for range 42 {
		w = send("/api/v1/session", "bad")
		if w.Code == 429 && w.Header().Get("Retry-After") != "" {
			return
		}
	}
	t.Fatal("no throttle")
}
