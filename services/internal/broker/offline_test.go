package broker

import (
	"bufio"
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestOfflineRunControl(t *testing.T)                 { testOfflineRunControl(t, false, "") }
func TestOfflineActivationRecoveryEndToEnd(t *testing.T) { testOfflineRunControl(t, true, "") }
func TestOfflineActivationLeaseFences(t *testing.T) {
	for _, fault := range []string{"after-reserve", "after-started"} {
		t.Run(fault, func(t *testing.T) { testOfflineRunControl(t, true, fault) })
	}
}
func TestOfflineActivationConfigurationFence(t *testing.T) {
	testOfflineRunControl(t, true, "config")
}

func TestOfflineActivationRejectsForeignProof(t *testing.T) {
	testOfflineRunControl(t, true, "foreign-proof")
}

func testOfflineRunControl(t *testing.T, activation bool, fault string) {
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
	cfg := offlineRuntime{ActivationV1: activation, Project: project, Tenant: tenant, Token: key(), Seed: key()}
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
	exec(t, db, "UPDATE public.projects SET name='offline-fixture-'||id::text WHERE id=$1", project)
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
	activationPath := fmt.Sprintf("/api/v1/runs/%s/offline-activation", lease.Run)
	readActivation := func(generation string) map[string]string {
		r := request(h, "GET", activationPath, tokens["worker"], nil, map[string]string{"Lease-Generation": generation})
		if r.Code != 200 {
			t.Fatalf("read activation got %d", r.Code)
		}
		var out map[string]string
		must(t, json.Unmarshal(r.Body.Bytes(), &out))
		return out
	}
	if activation {
		if out := readActivation("1"); out["state"] != "NOT_PREPARED" || out["task_id"] != "" {
			t.Fatal(out)
		}
		if res, e := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1}); e == nil || res.State != "NEEDS_REVIEW" {
			t.Fatal("unprepared dispatch was not refused")
		}
		exec(t, db, `CREATE FUNCTION public.t27_fail_activation() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN RAISE EXCEPTION 'synthetic activation outage'; END $$`)
		exec(t, db, "CREATE TRIGGER t27_fail_activation BEFORE INSERT ON public.offline_activations FOR EACH ROW EXECUTE FUNCTION public.t27_fail_activation()")
		if _, err := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1, Prepare: true}); err == nil {
			t.Fatal("activation insertion fault did not fail")
		}
		exec(t, db, "DROP FUNCTION public.t27_fail_activation() CASCADE")
		var missing bool
		must(t, db.QueryRow(`SELECT NOT EXISTS(SELECT FROM public.subtasks WHERE run_id=$1)
 AND NOT EXISTS(SELECT FROM public.offline_activations WHERE run_id=$1)`, lease.Run).Scan(&missing))
		if !missing {
			t.Fatal("task or activation escaped rolled-back prepare")
		}
		var results [2]Result
		var failures [2]error
		var wg sync.WaitGroup
		for i := range results {
			wg.Add(1)
			go func() {
				defer wg.Done()
				results[i], failures[i] = s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1, Prepare: true})
			}()
		}
		wg.Wait()
		for index, r := range results {
			must(t, failures[index])
			if r.State != "PREPARED" || r.Task == "" || r != results[0] {
				t.Fatal("concurrent prepare did not bind one task")
			}
		}
		if out := readActivation("1"); out["state"] != "PREPARED" || out["task_id"] != string(results[0].Task) {
			t.Fatal(out)
		}
		legacy := *s
		rollbackConfig := *s.offline
		rollbackConfig.ActivationV1 = false
		legacy.offline = &rollbackConfig
		if _, err := legacy.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1}); err == nil {
			t.Fatal("flag rollback allowed legacy dispatch")
		}
		if obs, err := legacy.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1, Observe: true}); err == nil || obs.Receipt != "" || obs.Action != "" {
			t.Fatal("flag rollback enabled the legacy observer for an activated run")
		}
		var actions, bindings int
		must(t, db.QueryRow(`SELECT (SELECT count(*) FROM public.action_requests WHERE run_id=$1),
		 (SELECT count(*) FROM public.offline_activations WHERE run_id=$1)`, lease.Run).Scan(&actions, &bindings))
		if actions != 0 || bindings != 1 {
			t.Fatal("prepare did not stay effect-free")
		}
	}
	if fault == "foreign-proof" {
		st := store.Store{DB: db}
		requested := c.OfflinePurchaseAction(lease.Run, planID(lease.Run, "purchase"))
		requested.Args.AmountCents = 79999
		actionID, e := st.Request(context.Background(), store.Principal{Project: project, Actor: "buyer"}, wire(t, requested))
		must(t, e)
		must(t, st.Decide(context.Background(), project, lease.Run, wire(t, c.Decision{SchemaVersion: "1.0", ActionID: actionID,
			Verdict: c.VerdictAllow, Reason: "fixture replays unrelated valid evidence", PolicyVersion: "procurement-sim-v1", Obligations: []c.Key{}})))
		principal := evidence.Principal{Project: project, Actor: "buyer"}
		ref := evidence.Action{Run: lease.Run, ID: actionID}
		must(t, s.Evidence.Start(context.Background(), principal, ref))
		var inputID, receiptID c.UUID
		must(t, db.QueryRow(`INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,quantity,unit_cents,item,color,expires_at)
 VALUES($1,$2,'create_order',$3,ARRAY['quote'],'order.create',20,4000,'chair','black',now()+interval '1 day') RETURNING id`,
			project, lease.Run, offlineResource).Scan(&inputID))
		must(t, db.QueryRow(`INSERT INTO public.broker_dispatch(action_id,project_id,run_id,input_id,amount_cents,model_alias,state)
 VALUES($1,$2,$3,$4,79999,'small','COMPLETED') RETURNING receipt_id`, actionID, project, lease.Run, inputID).Scan(&receiptID))
		must(t, s.Evidence.Receipt(context.Background(), principal, ref, receiptID, "ACK"))
		must(t, s.Evidence.Outcome(context.Background(), principal, ref, receiptID, evidence.ReadBack{Status: "VERIFIED", Source: "read_back", RecordID: actionID,
			Quantity: 20, AmountCents: 79999}))
		got, e := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1})
		if got.State != "NEEDS_REVIEW" || got.Receipt != "" || !errors.Is(e, ErrUncertain) {
			t.Fatal("accepted incompatible action as offline purchase", got, e)
		}
		path := "/api/v1/runs/" + string(lease.Run) + "/tasks/" + string(requested.TaskID) + "/receipt-status"
		resp := request(h, "GET", path, tokens["worker"], nil, map[string]string{"Lease-Generation": "1"})
		if resp.Code != 200 {
			t.Fatal("receipt status probe failed", resp.Code)
		}
		var body map[string]string
		must(t, json.Unmarshal(resp.Body.Bytes(), &body))
		if body["state"] != "NEEDS_REVIEW" || body["receipt_id"] != "" || body["action_id"] != "" {
			t.Fatal("published foreign proof through worker status")
		}
		legacy := *s
		rollbackConfig := *s.offline
		rollbackConfig.ActivationV1 = false
		legacy.offline = &rollbackConfig
		if obs, err := legacy.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1, Observe: true}); err == nil || obs.Receipt != "" || obs.Action != "" {
			t.Fatal("legacy observer leaked a marked run's persisted receipt")
		}
		return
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
	if fault == "config" {
		run := lease.Run
		st := store.Store{DB: db}
		ctx := context.WithValue(context.Background(), offlineGeneration{}, int64(1))
		a, e := st.Action(ctx, project, run, first.Action)
		must(t, e)
		claims, e := identity.NewClaims(tenant, project, "buyer", 1, time.Now(), time.Minute)
		must(t, e)
		signed, e := identity.Sign(s.offline.key, claims, time.Now())
		must(t, e)
		versions := registry.Versions{Agent: 1, Tool: 1, Model: 1, Resource: 1}
		key := planID(run, "purchase-grant")
		without := *s
		without.offline = nil
		wrong := *s
		wrongConfig := *s.offline
		must(t, db.QueryRow("SELECT gen_random_uuid()").Scan(&wrongConfig.Project))
		wrong.offline = &wrongConfig
		for _, svc := range []*Service{&without, &wrong} {
			if _, err := svc.Execute(context.Background(), signed, key, versions, wire(t, a)); !errors.Is(err, identity.ErrDenied) {
				t.Fatalf("generic ingress with missing or wrong config was not denied: %v", err)
			}
		}
		v, e := input(ctx, db, project, a, versions.Tool)
		must(t, e)
		remaining, e := budget(ctx, db, project, run)
		must(t, e)
		in := identity.Input{Request: registry.Request{ActionID: first.Action, GrantID: key, Versions: versions, QuotedAmountCents: &v.amount}, RemainingBusinessCents: &remaining}
		snap, e := s.IAM.Authorize(ctx, signed, in)
		must(t, e)
		for _, svc := range []*Service{&without, &wrong} {
			if _, err := svc.admit(ctx, signed, in, snap, v, nil); !errors.Is(err, identity.ErrDenied) {
				t.Fatalf("transactional admission with missing or wrong config was not denied: %v", err)
			}
		}
		_, e = s.admit(ctx, signed, in, snap, v, nil)
		must(t, e)
		for _, svc := range []*Service{&without, &wrong} {
			if _, err := svc.executeAdapter(ctx, snap, v); !errors.Is(err, identity.ErrDenied) {
				t.Fatalf("mixed adapter with persisted STARTED and wrong config was not denied: %v", err)
			}
		}
		f.expectCounts(t, 0, 0)
		return
	}
	if fault != "" {
		// Simulate expiry on the DB clock boundary without introducing runtime hooks.
		table := "public.broker_dispatch"
		if fault == "after-reserve" {
			table = "gateway_t09.call_quota_reservations"
		}
		exec(t, db, `CREATE FUNCTION public.t27_expire_offline_lease() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN UPDATE public.run_leases SET expires_at=clock_timestamp()-interval '1 second'
 WHERE run_id=NEW.run_id::uuid AND project_id=NEW.project_id::uuid; RETURN NEW; END $$`)
		defer exec(t, db, "DROP FUNCTION public.t27_expire_offline_lease() CASCADE")
		exec(t, db, "CREATE TRIGGER t27_expire_offline_lease AFTER INSERT ON "+table+
			" FOR EACH ROW EXECUTE FUNCTION public.t27_expire_offline_lease()")
		_, err := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 1, Expected: first.Action})
		if err == nil {
			t.Fatal("lease expiry did not fence the operation")
		}
		f.expectCounts(t, 0, 0)
		var state, journal string
		must(t, db.QueryRow(`SELECT COALESCE((SELECT state FROM public.broker_dispatch WHERE action_id=$1),''),
 (SELECT state FROM gateway_t09.call_quota_reservations WHERE request_id=$1::uuid::text)`, first.Action).Scan(&state, &journal))
		if fault == "after-reserve" && (state != "" || journal != "released") {
			t.Fatalf("expiry before STARTED did not release reservation: %s/%s", state, journal)
		}
		if fault == "after-started" && (state != "NEEDS_REVIEW" || journal != "dispatching") {
			t.Fatalf("expiry after STARTED did not preserve uncertainty: %s/%s", state, journal)
		}
		return
	}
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
	if activation {
		if r := request(h, "GET", activationPath, tokens["worker"], nil, map[string]string{"Lease-Generation": "1"}); r.Code != 403 {
			t.Fatal("stale selector generation")
		}
		if out := readActivation("2"); out["task_id"] != string(planID(lease.Run, "purchase")) {
			t.Fatal(out)
		}
	}
	if activation {
		terminal := make(chan int, 1)
		proxy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			discard := httptest.NewRecorder()
			s.ServeHTTP(discard, r)
			terminal <- discard.Code
			// Cut the live connection after the real handler returns, without
			// sending status, headers, or body to the recovery client.
			conn, _, err := w.(http.Hijacker).Hijack()
			if err == nil {
				_ = conn.Close()
			}
		}))
		defer proxy.Close()
		req, err := http.NewRequest("POST", proxy.URL+"/internal/v1/offline/step",
			bytes.NewReader(wire(t, offlineRequest{Run: lease.Run, Generation: 2, Expected: first.Action})))
		must(t, err)
		req.Header.Set("Authorization", "Bearer "+cfg.Token)
		req.Header.Set("Content-Type", "application/json")
		client := &http.Client{Timeout: 5 * time.Second}
		resp, err := client.Do(req)
		if resp != nil {
			resp.Body.Close()
		}
		if !errors.Is(err, io.EOF) {
			t.Fatalf("terminal response was not interrupted: %v", err)
		}
		select {
		case status := <-terminal:
			if status != 200 {
				t.Fatalf("discarded handler status %d", status)
			}
		case <-time.After(time.Second):
			t.Fatal("terminal handler did not commit")
		}
		f.expectCounts(t, 1, 1)
		call(h, "/api/v1/claims", tokens["worker"], nil, nil, 409)
		if _, e := s.advanceOffline(context.Background(), offlineRequest{Run: lease.Run, Generation: 99, Observe: true, Expected: first.Action}); e == nil {
			t.Fatal("legacy observer allowed in activated mode")
		}
		detailPath := "/api/v1/runs/" + string(lease.Run)
		detail := request(h, "GET", detailPath, tokens["owner"], nil, nil)
		if detail.Code != 200 {
			t.Fatal("owner could not read terminal run")
		}
		var snapshot struct{ Status string }
		must(t, json.Unmarshal(detail.Body.Bytes(), &snapshot))
		if snapshot.Status != "COMPLETED" {
			t.Fatal(snapshot)
		}
		auditServer := httptest.NewServer(h)
		defer auditServer.Close()
		eventPath := detailPath + "/events"
		if raw := request(h, "GET", eventPath, tokens["worker"], nil, nil); raw.Code != 403 {
			t.Fatal("worker reached owner audit")
		}
		var receipt string
		must(t, db.QueryRow("SELECT receipt_ref FROM public.receipts WHERE action_id=$1", first.Action).Scan(&receipt))
		auditReq, err := http.NewRequest("GET", auditServer.URL+eventPath, nil)
		must(t, err)
		auditReq.Header.Set("Authorization", "Bearer "+tokens["owner"])
		audit, err := client.Do(auditReq)
		must(t, err)
		defer audit.Body.Close()
		if audit.StatusCode != 200 {
			t.Fatal("owner audit unavailable", audit.StatusCode)
		}
		scan := bufio.NewScanner(audit.Body)
		found := false
		for scan.Scan() {
			if raw, ok := strings.CutPrefix(scan.Text(), "data: "); ok {
				var evt struct {
					Kind, Status string
					Action       string `json:"action_id"`
					Receipt      string `json:"receipt_ref"`
				}
				must(t, json.Unmarshal([]byte(raw), &evt))
				if evt.Kind == "outcome.recorded" && evt.Status == "VERIFIED" && evt.Action == string(first.Action) {
					found = evt.Receipt == receipt
					break
				}
			}
		}
		if !found {
			t.Fatalf("owner did not receive the exact verified receipt: %v", scan.Err())
		}
		f.expectCounts(t, 1, 1)

		if restoredDB := os.Getenv("NUSA_T27_RESTORE_DATABASE"); restoredDB != "" {
			verifyOfflineRestore(t, restoredDB, dir, keys, lease.Run, first.Action, receipt, project)
		}
		// An exact canonical task from a legacy run is not activation authority.
		brief.CaseID = "legacy-collision"
		var collision struct {
			Run        c.UUID `json:"run_id"`
			Generation int64
		}
		must(t, json.Unmarshal(call(h, "/api/v1/runs", tokens["owner"], wire(t, brief), map[string]string{"Idempotency-Key": "legacy-collision"}, 202), &collision))
		claimed := call(h, "/api/v1/claims", tokens["worker"], nil, nil, 200)
		must(t, json.Unmarshal(claimed, &collision))
		collidingTask := offlineTask(collision.Run, brief)
		must(t, (store.Store{DB: db}).AddTask(context.Background(), project, wire(t, collidingTask)))
		_, err = s.advanceOffline(context.Background(), offlineRequest{Run: collision.Run, Generation: collision.Generation, Prepare: true})
		if !errors.Is(err, store.ErrConflict) {
			t.Fatalf("enrolled a matching legacy task: %v", err)
		}
		var noActivation bool
		must(t, db.QueryRow("SELECT NOT EXISTS(SELECT FROM public.offline_activations WHERE run_id=$1)", collision.Run).Scan(&noActivation))
		if !noActivation {
			t.Fatal("collision wrote an activation")
		}

		brief.CaseID = "unprepared-reclaim"
		type activationLease struct {
			Run        c.UUID `json:"run_id"`
			Generation int64
		}
		var stranded activationLease
		must(t, json.Unmarshal(call(h, "/api/v1/runs", tokens["owner"], wire(t, brief), map[string]string{"Idempotency-Key": "unprepared-reclaim"}, 202), &stranded))
		expectedRun := stranded.Run
		must(t, json.Unmarshal(call(h, "/api/v1/claims", tokens["worker"], nil, nil, 200), &stranded))
		if stranded.Run != expectedRun || stranded.Generation != 1 {
			t.Fatal("wrong fresh lease")
		}
		exec(t, db, "UPDATE public.run_leases SET expires_at=clock_timestamp()-interval '1 second' WHERE run_id=$1", stranded.Run)
		must(t, json.Unmarshal(call(h, "/api/v1/claims", tokens["worker"], nil, nil, 200), &stranded))
		if stranded.Run != expectedRun || stranded.Generation != 2 {
			t.Fatal("wrong successor lease")
		}
		if _, err := s.advanceOffline(context.Background(), offlineRequest{Run: stranded.Run, Generation: 2, Prepare: true}); !errors.Is(err, store.ErrConflict) {
			t.Fatalf("replacement created authority for an unseen run: %v", err)
		}
		return
	}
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
