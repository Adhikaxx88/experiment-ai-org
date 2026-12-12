package store

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"os"
	"strings"
	"testing"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func wire(v any) []byte {
	b, err := json.Marshal(v)
	if err != nil {
		panic(err)
	}
	return b
}

func raceRequests(t *testing.T, fn func() (c.UUID, error)) c.UUID {
	t.Helper()
	type answer struct {
		id  c.UUID
		err error
	}
	results := make(chan answer, 16)
	start := make(chan struct{})
	for range cap(results) {
		go func() { <-start; id, err := fn(); results <- answer{id, err} }()
	}
	close(start)
	var first c.UUID
	for range cap(results) {
		v := <-results
		must(t, v.err)
		if v.id == "" || first != "" && first != v.id {
			t.Fatal("different IDs on replay")
		}
		first = v.id
	}
	return first
}

func TestPersistentState(t *testing.T) {
	if os.Getenv("NUSA_T02_TEST") != "1" {
		t.Skip("run scripts/check_t02.sh against a disposable cluster")
	}
	if os.Getenv("PGHOST") != "127.0.0.1" || os.Getenv("PGDATABASE") != "nusa" || os.Getenv("PGUSER") != "nusa" {
		t.Fatal("not a local test database")
	}
	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=3")
	must(t, err)
	defer db.Close()
	ctx := context.Background()
	s := Store{db}
	exec := func(q string, args ...any) { t.Helper(); _, err := db.Exec(q, args...); must(t, err) }
	count := func(q string, want int) {
		t.Helper()
		var got int
		must(t, db.QueryRow(q).Scan(&got))
		if got != want {
			t.Fatalf("%s: got %d want %d", q, got, want)
		}
	}
	// A benign marker is installed only by the temporary cluster harness.
	count("SELECT count(*) FROM public.t02_test_cluster", 1)
	var project, other c.UUID
	must(t, db.QueryRow("INSERT INTO public.projects(id,name) VALUES(gen_random_uuid(),'store-a') RETURNING id").Scan(&project))
	must(t, db.QueryRow("INSERT INTO public.projects(id,name) VALUES(gen_random_uuid(),'store-b') RETURNING id").Scan(&other))
	exec("INSERT INTO public.identities VALUES($1,'buyer','owner-a',true)", project)
	exec("INSERT INTO public.policy_versions VALUES($1,'p1',sha256('test'))", project)
	owner := Principal{project, "owner-a"}
	buyer := Principal{project, "buyer"}
	input := c.Case{SchemaVersion: "1.0", CaseID: "chairs", Goal: "Order 20 black chairs", Domain: "customer_ops", Owner: owner.Actor,
		Scope: c.Scope{Project: project, Resources: []c.Key{"store-a"}}, Risk: "consequential", InputRefs: []c.Key{"quote-7"},
		Limits: c.Limits{BusinessCents: 90000, MaxRequests: 10}, SuccessCriteria: []c.Text{"20 black chairs"}, Evidence: []c.Key{"receipt"}}
	create := func() (c.UUID, error) { return s.CreateRun(ctx, owner, "request-1", "v1", wire(input)) }
	// Deliberately fail the last statement of a transaction.
	exec("ALTER TABLE public.outbox ADD CONSTRAINT test_failure CHECK (false) NOT VALID")
	if _, err = create(); err == nil {
		t.Fatal("committed despite missing outbox")
	}
	count("SELECT count(*) FROM public.runs", 0)
	count("SELECT count(*) FROM public.cases", 0)
	count("SELECT count(*) FROM public.outbox", 0)
	exec("ALTER TABLE public.outbox DROP CONSTRAINT test_failure")
	run := raceRequests(t, create)
	count("SELECT count(*) FROM public.runs", 1)
	count("SELECT count(*) FROM public.outbox", 1)
	input.Goal = "changed"
	if _, err = create(); !errors.Is(err, ErrConflict) {
		t.Fatal("accepted changed case", err)
	}
	if _, err = s.CreateRun(ctx, Principal{other, owner.Actor}, "other", "v1", wire(input)); !errors.Is(err, ErrScope) {
		t.Fatal("cross-project creation")
	}
	if _, err = s.Run(ctx, other, run); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("cross-project read")
	}
	r, err := s.Run(ctx, project, run)
	must(t, err)
	if r.Status != "QUEUED" || r.Limits != input.Limits {
		t.Fatal(r)
	}
	if err = s.Transition(ctx, project, run, 1, "COMPLETED"); !errors.Is(err, ErrConflict) {
		t.Fatal("skipped state")
	}
	must(t, s.Transition(ctx, project, run, 1, "RUNNING"))
	if err = s.Transition(ctx, project, run, 1, "FAILED"); !errors.Is(err, ErrConflict) {
		t.Fatal("stale state version")
	}

	m, err := s.Claim(ctx, project)
	must(t, err)
	if _, err = s.Claim(ctx, project); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("double claim")
	}
	must(t, s.Finish(ctx, m, false))
	if _, err = s.Claim(ctx, project); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("ignored backoff")
	}
	exec("UPDATE public.outbox SET available_at=now()-interval '1 second'")
	retry, err := s.Claim(ctx, project)
	must(t, err)
	if retry.ID != m.ID || retry.Attempts != 2 {
		t.Fatal(retry)
	}
	exec("UPDATE public.outbox SET lease_until=now()-interval '1 second'")
	final, err := s.Claim(ctx, project)
	must(t, err)
	if err = s.Finish(ctx, retry, true); !errors.Is(err, ErrConflict) {
		t.Fatal("stale ACK")
	}
	must(t, s.Finish(ctx, final, true))
	if _, err = s.Claim(ctx, project); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("claimed delivered message")
	}

	task := c.Task{SchemaVersion: "1.0", TaskID: "00000000-0000-4000-a000-000000000001", RunID: run, Objective: "Verify quote", DoneWhen: []c.Text{"price confirmed"}, DependsOn: []c.UUID{}, Capability: "order", Workspace: "mock", AttemptLimit: 2}
	task.DependsOn = []c.UUID{task.TaskID}
	if err = s.AddTask(ctx, project, wire(task)); err == nil {
		t.Fatal("self-reference")
	}
	count("SELECT count(*) FROM public.subtasks", 0)
	task.DependsOn = []c.UUID{}
	must(t, s.AddTask(ctx, project, wire(task)))
	must(t, s.AddTask(ctx, project, wire(task)))
	a := c.ActionRequest{SchemaVersion: "1.0", RunID: run, TaskID: task.TaskID, Actor: buyer.Actor, Tool: "order", Resource: "store-a", Args: c.Arguments{InputRefs: []c.Key{"quote-7"}, AmountCents: 80000}, IdempotencyKey: "order-1"}
	request := func() (c.UUID, error) { return s.Request(ctx, buyer, wire(a)) }
	a.Resource = "store-b"
	if _, err = request(); !errors.Is(err, ErrScope) {
		t.Fatal("cross-resource request")
	}
	a.Resource = "store-a"
	exec("ALTER TABLE public.outbox ADD CONSTRAINT test_failure CHECK (false) NOT VALID")
	if _, err = request(); err == nil {
		t.Fatal("action committed despite missing outbox")
	}
	count("SELECT count(*) FROM public.action_requests", 0)
	exec("ALTER TABLE public.outbox DROP CONSTRAINT test_failure")
	id := raceRequests(t, request)
	a.Args.AmountCents++
	if _, err = request(); !errors.Is(err, ErrConflict) {
		t.Fatal("changed action", err)
	}
	a.Args.AmountCents--
	d := c.Decision{SchemaVersion: "1.0", ActionID: id, Verdict: "REQUIRE_APPROVAL", Reason: "Over threshold", PolicyVersion: "p1", Obligations: []c.Key{"receipt"}}
	exec("ALTER TABLE public.outbox ADD CONSTRAINT test_failure CHECK (false) NOT VALID")
	if err = s.Decide(ctx, project, run, wire(d)); err == nil {
		t.Fatal("decision committed despite missing outbox")
	}
	count("SELECT count(*) FROM public.approvals", 0)
	count("SELECT count(*) FROM public.action_decisions", 0)
	exec("ALTER TABLE public.outbox DROP CONSTRAINT test_failure")
	must(t, s.Decide(ctx, project, run, wire(d)))
	must(t, s.Decide(ctx, project, run, wire(d)))
	if got, err := request(); err != nil || got != id {
		t.Fatal("action replay during HOLD")
	}
	d.Verdict = "ALLOW"
	if err = s.Decide(ctx, project, run, wire(d)); !errors.Is(err, ErrConflict) {
		t.Fatal("changed verdict")
	}
	db.SetMaxIdleConns(0)
	savedCase, err := s.Case(ctx, project, run)
	must(t, err)
	if savedCase.Goal != "Order 20 black chairs" {
		t.Fatal("case changed on replay")
	}
	savedTask, err := s.Task(ctx, project, run, task.TaskID)
	must(t, err)
	savedAction, err := s.Action(ctx, project, run, id)
	must(t, err)
	savedDecision, err := s.Decision(ctx, project, run, id)
	must(t, err)
	if savedTask.Objective != task.Objective || savedAction.Args.AmountCents != 80000 || savedDecision.Verdict != "REQUIRE_APPROVAL" {
		t.Fatal("records changed on reconnect")
	}
	if _, err := s.Action(ctx, other, run, id); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("cross-project action")
	}
	if _, err := s.Decision(ctx, other, run, id); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("cross-project decision")
	}
	if _, err := s.Task(ctx, other, run, task.TaskID); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("cross-project task")
	}
	if _, err := s.Case(ctx, other, run); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("cross-project case")
	}
	r, err = s.Run(ctx, project, run)
	must(t, err)
	if r.Status != "WAITING_APPROVAL" || r.StateVersion != 3 {
		t.Fatal(r)
	}
	if err = s.Transition(ctx, project, run, 3, "RUNNING"); !errors.Is(err, ErrConflict) {
		t.Fatal("bypassed HOLD")
	}
	count("SELECT count(*) FROM public.action_requests", 1)
	count("SELECT count(*) FROM public.approvals WHERE status='HOLD'", 1)
	count("SELECT count(*) FROM public.outbox", 3)
	if _, err = db.Exec("INSERT INTO public.receipts VALUES($1,$2,$3,'fake')", other, run, id); err == nil || !strings.Contains(err.Error(), "foreign key") {
		t.Fatal("invalid scoped FK", err)
	}

	input.CaseID = "second"
	second, err := s.CreateRun(ctx, owner, "request-2", "v1", wire(input))
	must(t, err)
	must(t, s.Transition(ctx, project, second, 1, "RUNNING"))
	a.RunID = second
	if _, err = request(); err == nil {
		t.Fatal("accepted task of another run")
	}
	must(t, s.Transition(ctx, project, second, 2, "COMPLETED"))
	completed, err := s.Run(ctx, project, second)
	must(t, err)
	if completed.Status != "COMPLETED" {
		t.Fatal("succeeded mapping lost")
	}
	if err = s.Transition(ctx, project, second, 3, "RUNNING"); !errors.Is(err, ErrConflict) {
		t.Fatal("reopened terminal run")
	}
}
