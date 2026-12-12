package evidence_test

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	e "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/telemetry"
)

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}
func reject(t *testing.T, err error) {
	t.Helper()
	if err == nil {
		t.Fatal("unexpected success")
	}
}
func raw(v any) []byte {
	b, err := json.Marshal(v)
	if err != nil {
		panic(err)
	}
	return b
}

const trace = "abcdef0123456789abcdef0123456789"
const receipt c.UUID = "10000000-0000-4000-a000-000000000010"
const record c.UUID = "20000000-0000-4000-a000-000000000020"

var actual = e.ReadBack{Status: "VERIFIED", Source: "read_back", RecordID: record, Quantity: 20, AmountCents: 80000}

func TestPrivateDirectory(t *testing.T) {
	d := t.TempDir()
	t.Setenv("NUSA_ARTIFACT_DIR", d)
	t.Setenv("NUSA_RETENTION_DAYS", "30")
	must(t, os.Chmod(d, 0755))
	_, err := e.Open(nil)
	reject(t, err)
	must(t, os.Chmod(d, 0700))
	for _, bad := range []string{"-1", "0", "3651", "abc"} {
		t.Setenv("NUSA_RETENTION_DAYS", bad)
		_, err = e.Open(nil)
		reject(t, err)
	}
}

func TestClosedOutcome(t *testing.T) {
	s := new(e.Store)
	for _, o := range []e.ReadBack{{Status: "VERIFIED", Source: "read_back"}, {Status: "EVALUATOR_ERROR", Source: "evaluator", Quantity: 1},
		{Status: "VERIFIED", Source: "Bearer secret", RecordID: record}, {Status: "VERIFIED", Source: "evaluator", RecordID: "../secret"},
		{Status: "UNKNOWN", Source: "read_back", AmountCents: -1}} {
		if !errors.Is(s.Outcome(t.Context(), e.Principal{}, e.Action{}, receipt, o), c.ErrInvalid) {
			t.Fatal("accepted malformed observation")
		}
	}
}

func TestEvidence(t *testing.T) {
	phase := os.Getenv("NUSA_T03_TEST")
	if phase == "" {
		t.Skip("use bash scripts/check_t02.sh evidence")
	}
	if os.Getenv("PGHOST") != "127.0.0.1" || os.Getenv("PGDATABASE") != "nusa" || os.Getenv("PGUSER") != "nusa" || os.Getenv("LANGSMITH_API_KEY") != "" {
		t.Fatal("expected private local cluster without a provider")
	}
	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=3")
	must(t, err)
	defer db.Close()
	var marker int
	must(t, db.QueryRow("SELECT marker FROM public.t02_test_cluster").Scan(&marker))
	if marker != 1 {
		t.Fatal("bad marker")
	}
	ctx := telemetry.FromParent(t.Context(), "00-"+trace+"-0123456789abcdef-01")
	audit, err := e.Open(db)
	must(t, err)
	defer audit.Close()
	must(t, audit.Probe())
	state := store.Store{DB: db}
	owner := e.Principal{Actor: "owner-a"}
	var a e.Action
	if phase == "restart" {
		must(t, db.QueryRow(`SELECT q.project_id,q.run_id,q.id FROM public.action_requests q JOIN public.projects p ON p.id=q.project_id WHERE p.name='audit-primary' AND q.task_id='30000000-0000-4000-a000-000000000003'`).Scan(&owner.Project, &a.Run, &a.ID))
		verify(t, ctx, audit, owner, a)
		r, err := state.Run(ctx, owner.Project, a.Run)
		must(t, err)
		if r.Status != "COMPLETED" {
			t.Fatal("lost terminal state")
		}
		return
	}
	if phase != "write" {
		t.Fatal("unexpected phase")
	}
	exec := func(q string, args ...any) { t.Helper(); _, err := db.Exec(q, args...); must(t, err) }
	records, err := os.ReadFile("../../../tests/t02/records.json")
	must(t, err)
	var input struct {
		Case          c.Case
		Task          c.Task
		ActionRequest c.ActionRequest
		Decision      c.Decision
	}
	must(t, json.Unmarshal(records, &input))
	project := input.Case.Scope.Project
	owner.Project = project
	buyer := e.Principal{Project: project, Actor: "buyer"}
	other := e.Principal{Project: "d0000000-0000-4000-a000-000000000001", Actor: owner.Actor}
	auditor := e.Principal{Project: project, Actor: "auditor"}
	exec("INSERT INTO public.projects(id,name) VALUES($1,'audit-primary'),($2,'audit-other')", project, other.Project)
	exec("INSERT INTO public.identities VALUES($1,'buyer','owner-a',true)", project)
	exec("INSERT INTO public.policy_versions VALUES($1,'policy-1',sha256('test'))", project)
	exec("INSERT INTO public.evidence_readers VALUES($1,'auditor'),($2,'owner-a')", project, other.Project)
	input.Case.Goal = "Bearer never-copy-123"
	input.ActionRequest.Args.InputRefs = []c.Key{"sk-never-copy-123"}
	input.Decision.Reason = "password=never-copy-123"
	create := func(name string, task c.UUID, verdict c.Verdict) e.Action {
		t.Helper()
		input.Case.CaseID = c.Key(name)
		run, err := state.CreateRun(ctx, store.Principal{Project: project, Actor: owner.Actor}, c.Key(name), "v1", raw(input.Case))
		must(t, err)
		must(t, state.Transition(ctx, project, run, 1, "RUNNING"))
		input.Task.RunID, input.Task.TaskID = run, task
		must(t, state.AddTask(ctx, project, raw(input.Task)))
		input.ActionRequest.RunID, input.ActionRequest.TaskID = run, task
		id, err := state.Request(ctx, store.Principal{Project: project, Actor: buyer.Actor}, raw(input.ActionRequest))
		must(t, err)
		input.Decision.ActionID, input.Decision.Verdict = id, verdict
		must(t, state.Decide(ctx, project, run, raw(input.Decision)))
		return e.Action{Run: run, ID: id}
	}
	a = create("chairs", input.Task.TaskID, "REQUIRE_APPROVAL")
	reject(t, audit.Start(ctx, buyer, a))
	reject(t, audit.Receipt(ctx, buyer, a, receipt, "ACK"))
	exec("UPDATE public.approvals SET status='APPROVED' WHERE action_id=$1", a.ID)
	must(t, state.Transition(ctx, project, a.Run, 3, "RUNNING"))
	reject(t, audit.Start(ctx, other, a))
	reject(t, audit.Start(ctx, auditor, a))
	reject(t, audit.Start(ctx, e.Principal{Project: other.Project, Actor: buyer.Actor}, a))
	results := make(chan error, 8)
	for range cap(results) {
		go func() { results <- audit.Start(ctx, buyer, a) }()
	}
	wins := 0
	for range cap(results) {
		err = <-results
		if err == nil {
			wins++
		} else if !errors.Is(err, e.ErrConflict) {
			t.Fatal(err)
		}
	}
	if wins != 1 {
		t.Fatalf("starts=%d", wins)
	}
	reject(t, audit.Outcome(ctx, buyer, a, receipt, actual))
	exec("ALTER TABLE public.run_events ADD CONSTRAINT test_failure CHECK (false) NOT VALID")
	reject(t, audit.Receipt(ctx, buyer, a, receipt, "ACK"))
	exec("ALTER TABLE public.run_events DROP CONSTRAINT test_failure")
	for range 2 {
		must(t, audit.Receipt(ctx, buyer, a, receipt, "ACK"))
	}
	reject(t, audit.Receipt(ctx, buyer, a, receipt, "ERROR"))
	reject(t, audit.Outcome(ctx, buyer, a, record, actual))
	reject(t, state.Transition(ctx, project, a.Run, 4, "COMPLETED"))
	pending, err := audit.Snapshot(ctx, owner, a.Run)
	must(t, err)
	if pending.Verified || len(pending.Events) != 6 {
		t.Fatal("receipt is not actual outcome")
	}
	for range 2 {
		must(t, audit.Outcome(ctx, buyer, a, receipt, actual))
	}
	changed := actual
	changed.Quantity++
	reject(t, audit.Outcome(ctx, buyer, a, receipt, changed))
	artifact := verify(t, ctx, audit, owner, a)
	verify(t, ctx, audit, auditor, a)
	exec("DELETE FROM public.evidence_readers WHERE project_id=$1", project)
	for _, p := range []e.Principal{buyer, other, auditor} {
		_, err := audit.Snapshot(ctx, p, a.Run)
		if !errors.Is(err, e.ErrScope) {
			t.Fatal("leaked events", err)
		}
		_, err = audit.Artifact(ctx, p, a.Run, artifact)
		if !errors.Is(err, e.ErrScope) {
			t.Fatal("leaked artifact", err)
		}
	}
	for _, q := range []string{"UPDATE public.run_events SET seq=10", "DELETE FROM public.receipts", "TRUNCATE public.evidence_refs"} {
		_, err = db.Exec(q)
		reject(t, err)
	}
	path := filepath.Join(os.Getenv("NUSA_ARTIFACT_DIR"), string(artifact))
	original, err := os.ReadFile(path)
	must(t, err)
	if !bytes.Equal(original, raw(actual)) {
		t.Fatal("extra or missing artifact fields")
	}
	must(t, os.WriteFile(path, []byte("{}"), 0600))
	_, err = audit.Artifact(ctx, owner, a.Run, artifact)
	reject(t, err)
	_, err = audit.Snapshot(ctx, owner, a.Run)
	reject(t, err)
	reject(t, state.Transition(ctx, project, a.Run, 4, "COMPLETED"))
	must(t, os.Remove(path))
	must(t, os.Symlink("../outside", path))
	_, err = audit.Artifact(ctx, owner, a.Run, artifact)
	reject(t, err)
	must(t, os.Remove(path))
	must(t, os.WriteFile(path, original, 0600))
	must(t, state.Transition(ctx, project, a.Run, 4, "COMPLETED"))
	// Separate runs exercise denied execution and a failed judge with no fabricated score.
	denied := create("deny", "30000000-0000-4000-a000-000000000004", "DENY")
	reject(t, audit.Start(ctx, buyer, denied))
	bad := create("judge", "30000000-0000-4000-a000-000000000005", "ALLOW")
	must(t, audit.Start(ctx, buyer, bad))
	must(t, audit.Receipt(ctx, buyer, bad, record, "ACK"))
	must(t, audit.Outcome(ctx, buyer, bad, record, e.ReadBack{Status: "EVALUATOR_ERROR", Source: "evaluator"}))
	reject(t, state.Transition(ctx, project, bad.Run, 2, "COMPLETED"))
	_, err = audit.Artifact(ctx, owner, bad.Run, artifact)
	reject(t, err)
}

func verify(t *testing.T, ctx context.Context, s *e.Store, p e.Principal, a e.Action) c.UUID {
	t.Helper()
	snapshot, err := s.Snapshot(ctx, p, a.Run)
	must(t, err)
	if !snapshot.Verified || len(snapshot.Events) != 7 || strings.Contains(string(raw(snapshot)), "never-copy") {
		t.Fatal("missing evidence or unredacted data")
	}
	for i, ev := range snapshot.Events {
		if ev.Trace != trace || ev.Run != a.Run || ev.Seq != int64(i+1) || ev.ID == "" || ev.At.IsZero() {
			t.Fatal("broken trace")
		}
		if i > 0 && (ev.Agent != "buyer" || ev.Action != a.ID || ev.Task != "30000000-0000-4000-a000-000000000003" || ev.Tool != "order") {
			t.Fatal("bad action binding")
		}
		if i > 1 && (ev.Policy != "policy-1" || len(ev.ApprovalHash) != 64) {
			t.Fatal("bad approval")
		}
	}
	last := snapshot.Events[6]
	if last.Receipt != receipt || last.Actual == nil || *last.Actual != actual || len(last.Checksum) != 64 {
		t.Fatal("bad actual evidence")
	}
	observed, err := s.Artifact(ctx, p, a.Run, last.Artifact)
	must(t, err)
	if observed != actual {
		t.Fatal("wrong read-back")
	}
	return last.Artifact
}
