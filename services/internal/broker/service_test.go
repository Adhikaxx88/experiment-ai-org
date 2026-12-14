package broker

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"net/http"
	"net/http/httptest"
	"os"
	osexec "os/exec"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
)

const resource c.Key = "store.approved.simulation"
const tool c.Key = "create_order"
const fixturePolicy = `{"schema_version":"1.0","version":"iam-test-v1","default_decision":"DENY",
"risk_autonomy":{"routine":"ALLOW","exploratory":"ALLOW","consequential":"ALLOW","strategic":"REQUIRE_APPROVAL"},
"rules":[{"id":"low","subject":{"role":"procurement"},"action":"create_order","resource":"store.approved.simulation",
"condition":{"currency":"USD","min_amount_cents":0,"max_amount_cents":50000,"risks":["routine","consequential","strategic"]},
"decision":"ALLOW","obligations":["verify_receipt"]},
{"id":"hold","subject":{"role":"procurement"},"action":"create_order","resource":"store.approved.simulation",
"condition":{"currency":"USD","min_amount_cents":50001,"max_amount_cents":90000,"risks":["routine","consequential","strategic"]},
"decision":"REQUIRE_APPROVAL","obligations":["verify_receipt"]}]}`

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}
func wire(t *testing.T, v any) []byte { t.Helper(); b, e := json.Marshal(v); must(t, e); return b }
func exec(t *testing.T, db *sql.DB, q string, args ...any) {
	t.Helper()
	_, e := db.Exec(q, args...)
	must(t, e)
}
func addGrant(t *testing.T, db *sql.DB, project, run c.UUID, actor, tool c.Key, amount int64, delegable bool, parent any, expiry time.Time) c.UUID {
	t.Helper()
	var id c.UUID
	e := db.QueryRow(`INSERT INTO public.iam_grants(project_id,run_id,actor,agent_version,tool_id,tool_version,resource_id,resource_version,
	data_class,max_cents,delegable,parent_id,expires_at) VALUES($1,$2,$3,1,$4,1,$5,1,'internal',$6,$7,$8,$9) RETURNING grant_id`,
		project, run, actor, tool, resource, amount, delegable, parent, expiry).Scan(&id)
	must(t, e)
	return id
}

type fixture struct {
	db               *sql.DB
	handler          *Service
	api              http.Handler
	owner, assertion string
	action           c.ActionRequest
	grant, project   c.UUID
}

func setup(t *testing.T, amount int64) fixture { return setupOperation(t, amount, "order.create") }
func setupOperation(t *testing.T, amount int64, operation string) fixture {
	return setupCase(t, amount, operation, nil)
}

func setupCase(t *testing.T, amount int64, operation string, intake func(*sql.DB, *Service, c.Case) c.UUID) fixture {
	payments := operation == "crm-payments"
	if payments {
		operation = "crm.native"
	}
	monitoredModel := operation == "monitored_model"
	if monitoredModel {
		operation = "model.generate"
	}
	learningCase := operation == "learning"
	if learningCase {
		operation = "kb.read"
	}
	kbCase := operation == "knowledge"
	if kbCase {
		operation = "kb.put"
	}
	qualityCase := operation == "quality"
	messaging := operation == "communication"
	if messaging {
		operation = "kb.read"
	}
	if qualityCase {
		operation = "sandbox.quote"
	}
	tool := c.Key("create_order")
	if operation != "order.create" {
		tool = c.Key(operation)
		if operation == "office.native" {
			tool = "office.calendar.create"
		}
		if operation == "crm.native" {
			tool = "crm.add_to_cart"
			if payments {
				tool = "crm.validate_transfer"
			}
		}
	}
	t.Helper()
	nonce := os.Getenv("NUSA_T10_TEST_NONCE")
	if nonce == "" {
		t.Skip("run isolated T10 PostgreSQL acceptance")
	}
	if len(nonce) < 24 || os.Getenv("PGDATABASE") != "nusa" {
		t.Fatal("invalid fixture marker")
	}
	db, e := sql.Open("postgres", "sslmode=disable connect_timeout=2")
	must(t, e)
	t.Cleanup(func() { db.Close() })
	var found string
	must(t, db.QueryRow("SELECT nonce FROM public.t07_test_cluster").Scan(&found))
	if found != nonce {
		t.Fatal("refusing non-fixture database")
	}
	var tenant, project, task c.UUID
	must(t, db.QueryRow("SELECT gen_random_uuid(),gen_random_uuid(),gen_random_uuid()").Scan(&tenant, &project, &task))
	exec(t, db, "INSERT INTO public.projects(id,name) VALUES($1,'broker-synthetic-'||$1::uuid::text)", project)
	exec(t, db, "INSERT INTO public.iam_projects(project_id,tenant_id) VALUES($1,$2)", project, tenant)
	exec(t, db, `INSERT INTO public.identities(project_id,actor,human_owner,active) VALUES
	($1,'owner','owner',true),($1,'buyer','owner',true),($1,'helper','owner',true),($1,'reader','owner',true),($1,'unknown','owner',true)`, project)
	exec(t, db, "INSERT INTO public.iam_humans(project_id,actor,role,active) VALUES($1,'owner','approver',true)", project)
	exec(t, db, `INSERT INTO public.iam_models(project_id,alias,version,provider,native_model,capabilities,approved)
	VALUES($1,'small',1,'codex','fake-codex',ARRAY['orders'],true)`, project)
	exec(t, db, `INSERT INTO public.iam_agents(project_id,actor,version,owner_id,role,model_alias,model_version,capabilities,approved)
	VALUES($1,'buyer',1,'owner','procurement','small',1,ARRAY['orders'],true),
	($1,'helper',1,'owner','procurement','small',1,ARRAY['orders'],true),
	($1,'reader',1,'owner','read_only','small',1,ARRAY['orders'],true)`, project)
	exec(t, db, `INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved)
	VALUES($1,$2,1,ARRAY['procurement'],'orders','consequential','{"contract":"ActionRequest","version":"1.0"}',true)`, project, tool)
	exec(t, db, `INSERT INTO public.iam_resources(project_id,resource_id,version,data_class,approved)
	VALUES($1,$2,1,'internal',true),($1,'store.other',1,'restricted',true)`, project, resource)
	pub, priv, e := ed25519.GenerateKey(rand.Reader)
	must(t, e)
	exec(t, db, "INSERT INTO public.iam_keys(project_id,actor,version,public_key,active) VALUES($1,'buyer',1,$2,true)", project, []byte(pub))
	now := time.Now()
	cl, e := identity.NewClaims(tenant, project, "buyer", 1, now, 4*time.Minute)
	must(t, e)
	assertion, e := identity.Sign(priv, cl, now)
	must(t, e)
	dir := t.TempDir()
	must(t, os.Chmod(dir, 0700))
	t.Setenv("NUSA_ARTIFACT_DIR", dir)
	path := filepath.Join(dir, "policy.json")
	policyJSON := strings.ReplaceAll(fixturePolicy, "create_order", string(tool))
	if monitoredModel {
		policyJSON = strings.ReplaceAll(policyJSON, `"decision":"ALLOW"`, `"decision":"REQUIRE_APPROVAL"`)
	}
	if messaging || qualityCase || kbCase || learningCase || payments {
		var cfg map[string]any
		must(t, json.Unmarshal([]byte(policyJSON), &cfg))
		rules := cfg["rules"].([]any)
		ops := []string{"message.send", "message.ack"}
		if payments {
			ops = []string{"crm.execute_transfer"}
		}
		if qualityCase {
			ops = []string{"quality.verify", "quality.release", "message.send", "message.ack"}
		}
		if kbCase {
			ops = []string{"kb.get", "kb.search", "kb.delete", "kb.rag"}
		}
		if learningCase {
			ops = []string{"learning.propose"}
		}
		for _, op := range ops {
			var rule map[string]any
			must(t, json.Unmarshal(wire(t, rules[0]), &rule))
			rule["id"] = strings.ReplaceAll(op, ".", "_")
			rule["action"] = op
			rules = append(rules, rule)
		}
		cfg["rules"] = rules
		policyJSON = string(wire(t, cfg))
	}
	must(t, os.WriteFile(path, []byte(policyJSON), 0600))
	t.Setenv("NUSA_BROKER_POLICY_FILE", path)
	t.Setenv("NUSA_CODEX_MODELS", `{"small":"fake-codex"}`)
	s, e := Open(db, "", "")
	must(t, e)
	t.Cleanup(func() { s.Evidence.Close() })
	exec(t, db, "INSERT INTO public.policy_versions(project_id,version,digest) VALUES($1,$2,decode($3,'hex'))", project, s.IAM.Policy.Version(), s.IAM.Policy.Digest())
	ctx := context.Background()
	st := store.Store{DB: db}
	cs := c.Case{SchemaVersion: "1.0", CaseID: "procurement", Goal: "Order furniture", Domain: "business", Owner: "owner", Risk: c.RiskConsequential, Scope: c.Scope{Project: project, Resources: []c.Key{resource}}, InputRefs: []c.Key{"quote"}, Limits: c.Limits{BusinessCents: 100000, MaxRequests: 10}, SuccessCriteria: []c.Text{"verify persisted order"}, Evidence: []c.Key{"receipt"}}
	var run c.UUID
	if intake == nil {
		run, e = st.CreateRun(ctx, store.Principal{Project: project, Actor: "owner"}, "create", "fixture", wire(t, cs))
		must(t, e)
	} else {
		run = intake(db, s, cs)
		task = planID(run, "purchase")
	}
	current, e := st.Run(ctx, project, run)
	must(t, e)
	if current.Status != c.RunStatusRunning {
		must(t, st.Transition(ctx, project, run, current.StateVersion, c.RunStatusRunning))
	}
	must(t, st.AddTask(ctx, project, wire(t, c.Task{SchemaVersion: "1.0", TaskID: task, RunID: run, Objective: "Order approved quote", DoneWhen: []c.Text{"verified"}, DependsOn: []c.UUID{}, Capability: "orders", Workspace: "private", AttemptLimit: 1})))
	grant := addGrant(t, db, project, run, "buyer", tool, 100000, false, nil, time.Now().Add(time.Hour))
	exec(t, db, "INSERT INTO public.broker_adapters(project_id,tool,version,operation) VALUES($1,$2,1,$3)", project, tool, operation)
	if operation == "order.create" {
		exec(t, db, `INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,quantity,unit_cents,item,color,expires_at)
VALUES($1,$2,$3,$4,ARRAY['quote'],'order.create',20,$5,'chair','black',now()+interval '1 hour')`, project, run, tool, resource, amount/20)
	} else {
		exec(t, db, `INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,content,expires_at)
VALUES($1,$2,$3,$4,ARRAY['quote'],$5,$6,now()+interval '1 hour')`, project, run, tool, resource, operation, fixtureContent(operation))
	}
	limits := quota.Limits{Total: 1, Model: 1, Tool: 1, Concurrent: 1, Deadline: time.Now().Add(time.Hour)}
	if messaging || qualityCase || kbCase || learningCase || payments {
		limits.Total = 10
		limits.Tool = 10
	}
	scope := quota.Scope{ProjectID: string(project), RunID: string(run)}
	ledger := quota.Ledger{DB: db}
	must(t, ledger.ConfigureRun(ctx, scope, limits))
	scope.AgentID = "buyer"
	must(t, ledger.ConfigureAgent(ctx, scope, limits))
	key := strings.Repeat("b", 64)
	digest := sha256.Sum256([]byte(key))
	t.Setenv("NUSA_API_GRANTS", string(wire(t, []map[string]any{{"project": project, "actor": "owner", "role": "approver", "sha256": hex.EncodeToString(digest[:])}})))
	apiHandler, e := api.New(db, s.Evidence, func(context.Context) bool { return true })
	must(t, e)
	resp := request(apiHandler, "POST", "/api/v1/session", key, nil, nil)
	if resp.Code != 201 {
		t.Fatal(resp.Code)
	}
	var session struct{ Token string }
	must(t, json.Unmarshal(resp.Body.Bytes(), &session))
	action := c.ActionRequest{SchemaVersion: "1.0", RunID: run, TaskID: task, Actor: "buyer", Tool: tool, Resource: resource, Args: c.Arguments{InputRefs: []c.Key{"quote"}, AmountCents: amount}, IdempotencyKey: "order"}
	return fixture{db, s, apiHandler, session.Token, assertion.TransportValue(), action, grant, project}
}
func request(handler http.Handler, method, path, token string, body []byte, headers map[string]string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, path, bytes.NewReader(body))
	r.Header.Set("Authorization", "Bearer "+token)
	if body != nil {
		r.Header.Set("Content-Type", "application/json")
	}
	for k, v := range headers {
		r.Header.Set(k, v)
	}
	out := httptest.NewRecorder()
	handler.ServeHTTP(out, r)
	return out
}
func (f fixture) submit(t *testing.T) *httptest.ResponseRecorder {
	return request(f.handler, "POST", "/internal/v1/actions", f.assertion, wire(t, f.action), map[string]string{"Nusa-Grant": string(f.grant), "Nusa-Agent-Version": "1", "Nusa-Tool-Version": "1", "Nusa-Resource-Version": "1", "Nusa-Model-Version": "1"})
}
func (f fixture) approve(t *testing.T, id c.UUID) (string, string) {
	t.Helper()
	path := fmt.Sprintf("/api/v1/runs/%s/approvals/%s", f.action.RunID, id)
	get := request(f.api, "GET", path, f.owner, nil, nil)
	if get.Code != 200 {
		t.Fatal(get.Code, get.Body.String())
	}
	tag := get.Header().Get("ETag")
	post := request(f.api, "POST", path, f.owner, []byte(`{"decision":"APPROVED"}`), map[string]string{"If-Match": tag})
	if post.Code != 200 {
		t.Fatal(post.Code, post.Body.String())
	}
	return path, tag
}
func (f fixture) expectCounts(t *testing.T, orders, receipts int) {
	t.Helper()
	var actualOrders, actualReceipts int
	must(t, f.db.QueryRow(`SELECT (SELECT count(*) FROM public.broker_simulated_orders o JOIN public.broker_dispatch d USING(action_id) WHERE d.run_id=$1),(SELECT count(*) FROM public.receipts WHERE run_id=$1)`, f.action.RunID).Scan(&actualOrders, &actualReceipts))
	if actualOrders != orders || actualReceipts != receipts {
		t.Fatalf("orders=%d receipts=%d", actualOrders, actualReceipts)
	}
}
func TestProtectedOrder(t *testing.T) {
	f := setup(t, 80000)
	held := f.submit(t)
	if held.Code != 202 {
		t.Fatal(held.Code, held.Body.String())
	}
	var result Result
	must(t, json.Unmarshal(held.Body.Bytes(), &result))
	if result.State != "WAITING_APPROVAL" {
		t.Fatal(result)
	}
	f.expectCounts(t, 0, 0)
	restarted, e := Open(f.db, "", "")
	must(t, e)
	defer restarted.Evidence.Close()
	f.handler = restarted
	if f.submit(t).Code != 202 {
		t.Fatal("hold lost on restart")
	}
	path, tag := f.approve(t, result.Action)
	changed := f
	changed.action.Args.AmountCents = 79999
	if changed.submit(t).Code != 409 {
		t.Fatal("changed request reused approval")
	}
	f.expectCounts(t, 0, 0)
	var wg sync.WaitGroup
	for i := 0; i < 4; i++ {
		wg.Add(1)
		go func() { defer wg.Done(); f.submit(t) }()
	}
	wg.Wait()
	f.expectCounts(t, 1, 1)
	var qty int
	var cents int64
	var color, item string
	must(t, f.db.QueryRow("SELECT quantity,amount_cents,color,item FROM public.broker_simulated_orders WHERE action_id=$1", result.Action).Scan(&qty, &cents, &color, &item))
	if qty != 20 || cents != 80000 || color != "black" || item != "chair" {
		t.Fatal("incorrect order")
	}
	if f.submit(t).Code != 200 {
		t.Fatal("completed result unavailable")
	}
	f.expectCounts(t, 1, 1)
	if request(f.api, "POST", path, f.owner, []byte(`{"decision":"APPROVED"}`), map[string]string{"If-Match": tag}).Code != 409 {
		t.Fatal("approval replay accepted")
	}
}
func TestDeniedAndRevoked(t *testing.T) {
	t.Run("denied", func(t *testing.T) {
		f := setup(t, 95000)
		if got := f.submit(t); got.Code != 403 {
			t.Fatal(got.Code, got.Body.String())
		}
		f.expectCounts(t, 0, 0)
	})
	t.Run("revoked", func(t *testing.T) {
		f := setup(t, 80000)
		held := f.submit(t)
		var res Result
		must(t, json.Unmarshal(held.Body.Bytes(), &res))
		p, tag := f.approve(t, res.Action)
		if got := request(f.api, "POST", p, f.owner, []byte(`{"decision":"REVOKED"}`), map[string]string{"If-Match": tag}); got.Code != 200 {
			t.Fatal(got.Code, got.Body.String())
		}
		if got := f.submit(t); got.Code < 400 {
			t.Fatal("revocation accepted")
		}
		f.expectCounts(t, 0, 0)
	})
}

type fakeModel struct {
	calls    atomic.Int32
	planning bool
}

const testPlan = `{"tasks":[{"key":"measure","objective":"Measure stock","capability":"orders","done_when":["count verified"],"depends_on":[]},{"key":"report","objective":"Report count","capability":"orders","done_when":["count reported"],"depends_on":["measure"]}]}`

func (f *fakeModel) Execute(_ context.Context, model string, r providers.Request) (providers.Result, *providers.Problem) {
	if f.planning {
		var prompt struct {
			Goal      string
			Catalogue string `json:"approved_planning_context"`
		}
		if model != "fake-codex" || json.Unmarshal([]byte(r.Prompt), &prompt) != nil || prompt.Goal != "Order furniture" || prompt.Catalogue != "private approved content" {
			return providers.Result{}, &providers.Problem{HTTP: 400, Code: "wrong_case_prompt"}
		}
		f.calls.Add(1)
		return providers.Result{OutputText: testPlan}, nil
	}
	if model != "fake-codex" || r.Prompt != "private approved content" {
		return providers.Result{}, &providers.Problem{HTTP: 400, Code: "fixture_mismatch"}
	}
	f.calls.Add(1)
	return providers.Result{OutputText: "simulated model result"}, nil
}

func TestProtectedDataAndModel(t *testing.T) {
	for _, operation := range []string{"kb.read", "model.generate", "model.plan"} {
		t.Run(operation, func(t *testing.T) {
			f := setupOperation(t, 0, operation)
			model := &fakeModel{planning: operation == "model.plan"}
			if operation == "model.generate" || operation == "model.plan" {
				private := t.TempDir()
				must(t, os.Chmod(private, 0700))
				bearer := strings.Repeat("z", 40)
				g, err := providers.NewQuotaServer(bearer, map[string]string{"small": "fake-codex"}, model, private, quota.Ledger{DB: f.db})
				must(t, err)
				defer func() { g.Close(); _ = g.Release() }()
				httpGateway := httptest.NewServer(g)
				defer httpGateway.Close()
				f.handler.Gateway, err = providers.NewClient(httpGateway.URL, bearer)
				must(t, err)
			}
			bad := f
			bad.grant = "20000000-0000-4000-a000-000000000099"
			denied := bad.submit(t)
			if denied.Code != 403 || strings.Contains(denied.Body.String(), "private approved content") {
				t.Fatal("bad grant disclosed data", denied.Code)
			}
			res := f.submit(t)
			if res.Code != 200 {
				t.Fatal(res.Code, res.Body.String())
			}
			var out Result
			must(t, json.Unmarshal(res.Body.Bytes(), &out))
			expected := "private approved content"
			if operation == "model.generate" || operation == "model.plan" {
				expected = "simulated model result"
				if model.planning {
					expected = testPlan
					replay := f.submit(t)
					var saved Result
					must(t, json.Unmarshal(replay.Body.Bytes(), &saved))
					if replay.Code != 200 || saved.Output != testPlan || saved.Receipt != out.Receipt || model.calls.Load() != 1 {
						t.Fatalf("plan replay failed: %d %s", replay.Code, replay.Body.String())
					}
					blocked := bad.submit(t)
					if blocked.Code != 403 || strings.Contains(blocked.Body.String(), testPlan) {
						t.Fatal("unscoped plan replay")
					}

					var edges int
					must(t, f.db.QueryRow("SELECT count(*) FROM public.subtask_dependencies WHERE run_id=$1 AND subtask_id=$2 AND depends_on_subtask_id=$3", f.action.RunID, planID(f.action.RunID, "report"), planID(f.action.RunID, "measure")).Scan(&edges))
					if edges != 1 {
						t.Fatal("missing planned dependency")
					}
				}
				if model.calls.Load() != 1 {
					t.Fatal("model did not execute once")
				}
			}
			if out.State != "COMPLETED" || out.Output != expected || out.Receipt == "" {
				t.Fatal("authorized output missing")
			}
			f.expectCounts(t, 0, 1)
			next := f
			next.action.IdempotencyKey = "second"
			if out := next.submit(t); out.Code != 429 {
				t.Fatalf("expected quota exhaustion, got %d %s", out.Code, out.Body.String())
			}
			if model.calls.Load() > 1 {
				t.Fatal("quota exhaustion dispatched model")
			}
			f.expectCounts(t, 0, 1)
		})
	}
}

func TestUncertainExecutionNeverRetries(t *testing.T) {
	f := setup(t, 10000)
	// Simulate the endpoint failing after admission. The transaction fails;
	// an external adapter would leave its actual outcome uncertain here.
	exec(t, f.db, `CREATE FUNCTION public.t10_injected_failure() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'injected post-admission failure'; END $$`)
	exec(t, f.db, "CREATE TRIGGER t10_injected_failure BEFORE INSERT ON public.broker_simulated_orders FOR EACH ROW EXECUTE FUNCTION public.t10_injected_failure()")
	defer exec(t, f.db, "DROP FUNCTION public.t10_injected_failure() CASCADE")
	first := f.submit(t)
	if first.Code != 503 {
		t.Fatal(first.Code, first.Body.String())
	}
	replay := f.submit(t)
	var state Result
	must(t, json.Unmarshal(replay.Body.Bytes(), &state))
	if replay.Code != 409 || state.State != "NEEDS_REVIEW" {
		t.Fatal(replay.Code, state)
	}
	f.expectCounts(t, 0, 0)
}

func TestExpiredApproval(t *testing.T) {
	f := setup(t, 80000)
	// Change only the initial deadline for this synthetic run. Production expiry
	// and subsequent transitions still use PostgreSQL clock_timestamp().
	exec(t, f.db, `CREATE FUNCTION public.t10_short_hold() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.expires_at=clock_timestamp()+interval '200 milliseconds'; RETURN NEW; END $$`)
	exec(t, f.db, "CREATE TRIGGER t10_short_hold BEFORE INSERT ON public.approvals FOR EACH ROW EXECUTE FUNCTION public.t10_short_hold()")
	defer exec(t, f.db, "DROP FUNCTION public.t10_short_hold() CASCADE")
	held := f.submit(t)
	if held.Code != 202 {
		t.Fatal(held.Code)
	}
	time.Sleep(250 * time.Millisecond)
	if got := f.submit(t); got.Code != 403 {
		t.Fatal(got.Code)
	}
	var status string
	must(t, f.db.QueryRow("SELECT status FROM public.approvals WHERE run_id=$1", f.action.RunID).Scan(&status))
	if status != "EXPIRED" {
		t.Fatal(status)
	}
	f.expectCounts(t, 0, 0)
}

func TestReconcileOnlyAfterIndependentReadback(t *testing.T) {
	f := setup(t, 10000)
	// Lose the receipt transaction after a successful off-ledger order write.
	exec(t, f.db, `CREATE FUNCTION public.t10_lose_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'synthetic receipt outage'; END $$`)
	exec(t, f.db, "CREATE TRIGGER t10_lose_receipt BEFORE INSERT ON public.receipts FOR EACH ROW EXECUTE FUNCTION public.t10_lose_receipt()")
	out := f.submit(t)
	if out.Code != 503 {
		t.Fatal(out.Code, out.Body.String())
	}
	var result Result
	must(t, json.Unmarshal(out.Body.Bytes(), &result))
	f.expectCounts(t, 1, 0)
	exec(t, f.db, "DROP FUNCTION public.t10_lose_receipt() CASCADE")
	if got := f.submit(t); got.Code != 409 {
		t.Fatal("blind retry permitted")
	}
	for i := 0; i < 2; i++ {
		reconciled, err := f.handler.Reconcile(context.Background(), f.project, f.action.RunID, result.Action)
		must(t, err)
		if reconciled.State != "COMPLETED" || reconciled.Receipt == "" {
			t.Fatal(reconciled)
		}
	}
	f.expectCounts(t, 1, 1)
}

func TestStalePolicyStopsDispatch(t *testing.T) {
	f := setup(t, 80000)
	held := f.submit(t)
	var v Result
	must(t, json.Unmarshal(held.Body.Bytes(), &v))
	f.approve(t, v.Action)
	// Different bytes with the same version cannot replace the independent digest pin.
	replacement := []byte(strings.Replace(fixturePolicy, "verify_receipt", "operator_review", 1))
	must(t, os.WriteFile(os.Getenv("NUSA_BROKER_POLICY_FILE"), replacement, 0600))
	changed, err := Open(f.db, "", "")
	must(t, err)
	defer changed.Evidence.Close()
	f.handler = changed
	if got := f.submit(t); got.Code < 400 {
		t.Fatal("stale policy permitted dispatch")
	}
	f.expectCounts(t, 0, 0)
}

func fixtureContent(operation string) string {
	switch operation {
	case "crm.native":
		return `{"customer_id":"CUST-501","product_id":"PROD-1003","quantity":1}`
	case "sandbox.quote":
		return `{"units":20,"unit_price_cents":4000}`
	case "sandbox.format-go":
		return `{"source":"package p\nvar x=1"}`
	default:
		return "private approved content"
	}
}

func TestSandboxDispatch(t *testing.T) {
	for _, tc := range []struct{ operation, output string }{{"sandbox.quote", `{"total_cents":80000}`}, {"sandbox.format-go", `{"formatted":"package p\n\nvar x = 1\n"}`}} {
		t.Run(tc.operation, func(t *testing.T) {
			f := setupOperation(t, 0, tc.operation)
			prepareSandbox(t, f)
			cfg := &f.handler.Sandbox
			bad := f
			bad.grant = "20000000-0000-4000-a000-000000000099"
			if denied := bad.submit(t); denied.Code != 403 {
				t.Fatal(denied.Code, denied.Body.String())
			}
			f.expectCounts(t, 0, 0)
			res := f.submit(t)
			if res.Code != 200 {
				t.Fatal(res.Code, res.Body.String())
			}
			var out Result
			must(t, json.Unmarshal(res.Body.Bytes(), &out))
			if out.State != "COMPLETED" || out.Output != tc.output || out.Receipt == "" {
				t.Fatalf("unexpected %v", out)
			}
			replay := f.submit(t)
			if replay.Code != 200 {
				t.Fatal(replay.Code)
			}
			f.expectCounts(t, 0, 1)
			entries, err := os.ReadDir(cfg.WorkspaceRoot)
			must(t, err)
			if len(entries) != 0 {
				t.Fatal("workspace leaked")
			}
		})
	}
}

func prepareSandbox(t *testing.T, f fixture) {
	t.Helper()
	repo := t.TempDir()
	git := func(args ...string) string {
		t.Helper()
		cmd := osexec.Command("git", append([]string{"-C", repo}, args...)...)
		b, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("%s %v", b, err)
		}
		return strings.TrimSpace(string(b))
	}
	git("init", "--quiet")
	git("-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "--allow-empty", "-qm", "base")
	cfg := &f.handler.Sandbox
	cfg.Repository = repo
	cfg.Revision = git("rev-parse", "HEAD")
	cfg.WorkspaceRoot = t.TempDir()
	cfg.GuestFile = filepath.Join(t.TempDir(), "guest.wasm")
	cmd := osexec.Command("go", "build", "-buildvcs=false", "-o", cfg.GuestFile, "../../cmd/domain-guest")
	cmd.Env = append(os.Environ(), "GOOS=wasip1", "GOARCH=wasm", "CGO_ENABLED=0")
	if b, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("guest: %s %v", b, err)
	}

}
