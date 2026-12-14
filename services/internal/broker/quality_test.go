package broker

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"fmt"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
	"net/http"
	"net/http/httptest"
	"os"
	osexec "os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestQualityRelease(t *testing.T) {
	testQualityDestination(t, "simulation.result", 0)
}

func TestProductQueueAdmission(t *testing.T) {
	testQualityDestination(t, "product.result", 1)
}

func testQualityDestination(t *testing.T, destination string, expectedEntries int) {
	var workerAPI http.Handler
	var workerToken, outsideToken string
	var claimedGeneration int
	var f fixture
	if expectedEntries == 0 {
		f = setupOperation(t, 0, "quality")
	} else {
		f = setupCase(t, 0, "quality", func(db *sql.DB, service *Service, cs c.Case) c.UUID {
			project := cs.Scope.Project
			run, err := (store.Store{DB: db}).CreateRun(context.Background(), store.Principal{Project: project, Actor: "owner"}, "create", "product", wire(t, cs))
			must(t, err)
			key := strings.Repeat("d", 64)
			digest := fmt.Sprintf("%x", sha256.Sum256([]byte(key)))
			outsideKey := strings.Repeat("e", 64)
			t.Setenv("NUSA_WORKER_GRANT", key)
			t.Setenv("NUSA_API_GRANTS", string(wire(t, []map[string]any{
				{"project": project, "actor": "scheduler", "role": "worker", "sha256": digest},
				{"project": planID(run, "outside_project"), "actor": "scheduler", "role": "worker", "sha256": fmt.Sprintf("%x", sha256.Sum256([]byte(outsideKey)))}})))
			workerAPI, err = api.New(db, service.Evidence, func(context.Context) bool { return true })
			must(t, err)
			login := request(workerAPI, "POST", "/api/v1/session", key, nil, nil)
			if login.Code != 201 {
				t.Fatal("worker login", login.Code)
			}
			var session struct{ Token string }
			must(t, json.Unmarshal(login.Body.Bytes(), &session))
			workerToken = session.Token
			outsideLogin := request(workerAPI, "POST", "/api/v1/session", outsideKey, nil, nil)
			if outsideLogin.Code != 201 {
				t.Fatal(outsideLogin.Code)
			}
			must(t, json.Unmarshal(outsideLogin.Body.Bytes(), &session))
			outsideToken = session.Token
			claim := request(workerAPI, "POST", "/api/v1/claims", workerToken, nil, nil)
			if claim.Code != 200 {
				t.Fatal("worker claim", claim.Code)
			}
			var claimed struct {
				Generation int
				Run        c.UUID `json:"run_id"`
			}
			must(t, json.Unmarshal(claim.Body.Bytes(), &claimed))
			if claimed.Run != run || claimed.Generation < 1 {
				t.Fatal("wrong run claim")
			}
			claimedGeneration = claimed.Generation
			return run
		})
	}
	prepareSandbox(t, f)
	run := f.action.RunID
	origin := f.submit(t)
	if origin.Code != 200 {
		t.Fatal(origin.Code, origin.Body.String())
	}
	var seed Result
	must(t, json.Unmarshal(origin.Body.Bytes(), &seed))
	digest := fmt.Sprintf("%x", sha256.Sum256([]byte(seed.Output)))
	helper := helperFixture(t, f)
	for _, op := range []string{"quality.verify", "quality.release", "message.send", "message.ack"} {
		exec(t, f.db, "INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved) SELECT project_id,$2,version,roles,capability,risk,input_schema,approved FROM public.iam_tools WHERE project_id=$1 AND tool_id='sandbox.quote'", f.project, op)
		exec(t, f.db, "INSERT INTO public.broker_adapters(project_id,tool,version,operation) VALUES($1,$2,1,$2)", f.project, op)
	}
	bind := func(base fixture, op, ref string, input any) fixture {
		base.action.Tool = c.Key(op)
		base.action.IdempotencyKey = c.Key(ref)
		base.action.Args.InputRefs = []c.Key{c.Key(ref)}
		base.grant = addGrant(t, f.db, f.project, run, base.action.Actor, c.Key(op), 100, false, nil, time.Now().Add(time.Hour))
		exec(t, f.db, "INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,content,expires_at) VALUES($1,$2,$3,$4,ARRAY[$5::text],$3,$6,now()+interval '1 hour')", f.project, run, op, resource, ref, string(wire(t, input)))
		return base
	}
	check := func(req fixture) Result {
		resp := req.submit(t)
		if resp.Code != 200 {
			t.Fatal(req.action.IdempotencyKey, resp.Code, resp.Body.String())
		}
		var result Result
		must(t, json.Unmarshal(resp.Body.Bytes(), &result))
		return result
	}
	rejected := check(bind(helper, "quality.verify", "reject", map[string]any{"candidate": seed.Action, "sha256": strings.Repeat("0", 64)}))
	if !strings.Contains(rejected.Output, "REJECTED") {
		t.Fatal(rejected)
	}
	verified := check(bind(helper, "quality.verify", "verify", map[string]any{"candidate": seed.Action, "sha256": digest}))
	if !strings.Contains(verified.Output, "VERIFIED") {
		t.Fatal(verified)
	}
	release := bind(f, "quality.release", "publish", map[string]any{"verification": verified.Action, "sha256": digest, "destination": destination})
	if expectedEntries > 0 {
		release.action.IdempotencyKey = c.Key(f.action.TaskID)
	}
	done := check(release)
	if done.Output != digest || done.Receipt == "" {
		t.Fatal(done)
	}
	replay := check(release)
	if replay.Receipt != done.Receipt {
		t.Fatal("duplicate release receipt")
	}
	var actual string
	must(t, f.db.QueryRow("SELECT content FROM public.quality_releases WHERE run_id=$1", run).Scan(&actual))
	if actual != seed.Output {
		t.Fatal("release differs from verified artifact")
	}
	invalid := bind(f, "quality.release", "publish_invalid", map[string]any{"verification": rejected.Action, "sha256": digest, "destination": "other"})
	if resp := invalid.submit(t); resp.Code < 400 {
		t.Fatal("released rejected candidate")
	}
	var count int
	must(t, f.db.QueryRow("SELECT count(*) FROM public.quality_releases WHERE run_id=$1", run).Scan(&count))
	var queued int
	must(t, f.db.QueryRow(`SELECT count(*) FROM public.product_merge_entries e
		JOIN public.quality_releases r ON r.action_id=e.release_id
		JOIN public.receipts receipt ON receipt.action_id=e.release_id
		WHERE e.project_id=$1 AND e.run_id=$2 AND receipt.receipt_ref=$3 AND r.sha256=$4`,
		f.project, run, done.Receipt, digest).Scan(&queued))
	if queued != expectedEntries {
		t.Fatalf("expected %d queued releases, got %d", expectedEntries, queued)
	}
	if count != 1 {
		t.Fatal(count)
	}
	if expectedEntries > 0 {
		parent := f.action.TaskID
		python := os.Getenv("NUSA_T24_PLANNER_PYTHON")
		versions := map[string]string{"Nusa-Agent-Version": "1", "Nusa-Tool-Version": "1", "Nusa-Resource-Version": "1", "Nusa-Model-Version": "1"}
		entry := func(req fixture) map[string]any {
			env := "NUSA_TEST_ASSERTION_" + string(req.action.Actor)
			t.Setenv(env, req.assertion)
			return map[string]any{"action": req.action, "grant": req.grant, "versions": versions, "assertion_env": env}
		}
		actions := map[string]any{"buyer": map[string]any{"release": entry(release)}}
		binding := map[string]any{"run_id": run, "concurrency": 1, "actions": actions, "agents": []map[string]any{
			{"actor": "buyer", "model_alias": "small", "capabilities": []string{"release"}},
			{"actor": "helper", "model_alias": "small", "capabilities": []string{"quote"}}}}
		checkpoint := filepath.Join(t.TempDir(), "scheduler.db")
		server := httptest.NewServer(f.handler)
		defer server.Close()
		controlServer := httptest.NewServer(workerAPI)
		defer controlServer.Close()
		wave := func(phase string) {
			cmd := osexec.Command(python, "-B", "-m", "tests.e2e.handoff_wave")
			cmd.Dir = "../../.."
			cmd.Stdin = strings.NewReader(string(wire(t, map[string]any{"phase": phase, "control": strings.TrimPrefix(controlServer.URL, "http://"), "generation": claimedGeneration, "checkpoint": checkpoint, "address": strings.TrimPrefix(server.URL, "http://"), "binding": binding})))
			if out, err := cmd.CombinedOutput(); err != nil {
				t.Fatalf("scheduler %s: %v %s", phase, err, out)
			}
		}
		if python != "" {
			wave("parent")
		}
		path := "/api/v1/runs/" + string(run) + "/release-completion/" + string(done.Action)
		if out := request(workerAPI, "POST", path, outsideToken, nil, map[string]string{"Lease-Generation": "1", "Task-ID": string(parent), "Release-Receipt": string(done.Receipt)}); out.Code != 409 {
			t.Fatal("cross-project completion", out.Code)
		}
		for _, test := range []struct {
			generation, receipt string
			code                int
		}{
			{"2", string(done.Receipt), 409}, {"1", string(parent), 409}, {"1", string(done.Receipt), 200}, {"1", string(done.Receipt), 200},
		} {
			out := request(workerAPI, "POST", path, workerToken, nil, map[string]string{"Lease-Generation": test.generation, "Release-Receipt": test.receipt, "Task-ID": string(parent)})
			if out.Code != test.code {
				t.Fatalf("leased completion got %d want %d: %s", out.Code, test.code, out.Body.String())
			}
		}
		child := planID(run, "dependent")
		task := c.Task{SchemaVersion: "1.0", TaskID: child, RunID: run, Objective: "Verify dependent quote", DoneWhen: []c.Text{"verified"}, DependsOn: []c.UUID{parent}, Capability: "orders", Workspace: "private", AttemptLimit: 1}
		must(t, (store.Store{DB: f.db}).AddTask(context.Background(), f.project, wire(t, task)))
		f.action.TaskID = child
		helper.action.TaskID = child
		f.action.IdempotencyKey = "dependent_quote"
		performer, verifier := f, helper
		if python != "" {
			performer, verifier = helper, f
		}
		quote := bind(performer, "sandbox.quote", "dependent_quote", map[string]any{"units": 2, "unit_price_cents": 100})
		if python != "" {
			quote.action.IdempotencyKey = c.Key(child)
			exec(t, f.db, "INSERT INTO public.communication_members VALUES($1,$2,'buyer',true),($1,$2,'helper',false)", f.project, run)
			id := planID(run, "quote_handoff")
			msg := envelope{Message: id, Receiver: "helper", Kind: "handoff", Context: "Review the verified quote", Evidence: done.Action, Expires: time.Now().Add(5 * time.Minute)}
			send := bind(f, "message.send", "child_send", msg)
			ack := bind(helper, "message.ack", "child_ack", map[string]any{"message_id": id})
			binding["handoffs"] = map[string]any{"dependent": map[string]any{"purchase": map[string]any{"send": entry(send), "ack": entry(ack)}}}
			actions["helper"] = map[string]any{"quote": entry(quote)}
			wave("child")
			wave("restarted")
			var count, acks int
			must(t, f.db.QueryRow("SELECT count(*),(SELECT count(*) FROM public.message_acknowledgements WHERE message_id=$2) FROM public.broker_dispatch d JOIN public.broker_inputs i ON i.id=d.input_id WHERE d.run_id=$1 AND i.refs=ARRAY['dependent_quote']", run, id).Scan(&count, &acks))
			if count != 1 || acks != 1 {
				t.Fatal("duplicate child or ACK", count, acks)
			}
		}
		next := check(quote)
		nextDigest := fmt.Sprintf("%x", sha256.Sum256([]byte(next.Output)))
		proof := check(bind(verifier, "quality.verify", "dependent_verify", map[string]any{"candidate": next.Action, "sha256": nextDigest}))
		check(bind(f, "quality.release", "dependent_publish", map[string]any{"verification": proof.Action, "sha256": nextDigest, "destination": "product.dependent"}))
	}
}
