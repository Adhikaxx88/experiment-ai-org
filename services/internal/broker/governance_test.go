package broker

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/governance"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/policy"
)

func TestGovernedPolicyLifecycle(t *testing.T) {
	f := setupOperation(t, 0, "learning")
	ctx := context.Background()
	run := f.action.RunID
	baseline, err := os.ReadFile(os.Getenv("NUSA_BROKER_POLICY_FILE"))
	must(t, err)
	must(t, governance.Bootstrap(ctx, f.db, f.project, baseline))
	base, err := governance.Active(ctx, f.db, f.project, false)
	must(t, err)
	seed := f.submit(t)
	if seed.Code != 200 {
		t.Fatal(seed.Code, seed.Body.String())
	}
	var evidence Result
	must(t, json.Unmarshal(seed.Body.Bytes(), &evidence))
	exec(t, f.db, "INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved) SELECT project_id,'learning.propose',version,roles,capability,risk,input_schema,approved FROM public.iam_tools WHERE project_id=$1 AND tool_id='kb.read'", f.project)
	exec(t, f.db, "INSERT INTO public.broker_adapters VALUES($1,'learning.propose',1,'learning.propose')", f.project)
	var document map[string]any
	must(t, json.Unmarshal(baseline, &document))
	document["version"] = "proposal-v2"
	for _, item := range document["rules"].([]any) {
		r := item.(map[string]any)
		if r["action"] == "kb.read" {
			r["decision"] = "DENY"
		}
	}
	req := f
	req.action.Tool = "learning.propose"
	req.action.Args.InputRefs = []c.Key{"candidate"}
	req.action.IdempotencyKey = "proposal"
	req.grant = addGrant(t, f.db, f.project, run, "buyer", "learning.propose", 100, false, nil, time.Now().Add(time.Hour))
	content := wire(t, map[string]any{"kind": "policy", "base": base.ID, "evidence_action": evidence.Action, "candidate": document, "recommendation": "Restrict KB reads for this synthetic project"})
	exec(t, f.db, "INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,content,expires_at) VALUES($1,$2,'learning.propose',$3,ARRAY['candidate'],'learning.propose',$4,now()+interval '1 hour')", f.project, run, resource, string(content))
	resp := req.submit(t)
	if resp.Code != 200 {
		t.Fatal(resp.Code, resp.Body.String())
	}
	var proposed Result
	must(t, json.Unmarshal(resp.Body.Bytes(), &proposed))
	var metadata struct{ Digest string }
	must(t, json.Unmarshal([]byte(proposed.Output), &metadata))
	current, err := governance.Active(ctx, f.db, f.project, false)
	must(t, err)
	if current.ID != base.ID {
		t.Fatal("proposal activated itself")
	}
	owner := "policy_owner"
	exec(t, f.db, "INSERT INTO public.identities VALUES($1,$2,$2,true)", f.project, owner)
	exec(t, f.db, "INSERT INTO public.iam_humans VALUES($1,$2,'owner',true)", f.project, owner)
	key := strings.Repeat("d", 64)
	h := sha256.Sum256([]byte(key))
	t.Setenv("NUSA_API_GRANTS", string(wire(t, []map[string]any{{"project": f.project, "actor": owner, "role": "owner", "sha256": hex.EncodeToString(h[:])}})))
	server, err := api.New(f.db, f.handler.Evidence, func(context.Context) bool { return true })
	must(t, err)
	session := request(server, "POST", "/api/v1/session", key, nil, nil)
	if session.Code != 201 {
		t.Fatal("owner login", session.Code)
	}
	var signed struct{ Token string }
	must(t, json.Unmarshal(session.Body.Bytes(), &signed))
	change := func(handler http.Handler, token, id, mode, digest string, generation int) int {
		return request(handler, "POST", "/api/v1/governance/"+id+"/"+mode, token, wire(t, map[string]any{"generation": generation, "digest": digest}), nil).Code
	}
	if code := change(f.api, f.owner, string(proposed.Action), "promote", metadata.Digest, 1); code != 403 {
		t.Fatal("approver promoted", code)
	}
	if code := change(server, signed.Token, string(proposed.Action), "promote", metadata.Digest, 1); code != 422 {
		t.Fatal("missing suites accepted", code)
	}
	yes := true
	amount := int64(0)
	budget := int64(10000)
	scenario := policy.Context{ProjectID: f.project, RunID: run, TaskID: req.action.TaskID, Actor: "buyer", Role: "procurement", Tool: req.action.Tool, Resource: resource, RegistryApproved: &yes, TaskReady: &yes, RunStatus: c.RunStatusRunning, Risk: c.RiskConsequential, ScopeResources: []c.Key{resource}, Currency: "USD", QuotedAmountCents: &amount, RemainingBusinessCents: &budget}
	for _, part := range []string{"regression", "holdout"} {
		expected := "ALLOW"
		if part == "holdout" {
			expected = "DENY"
			scenario.ScopeResources = []c.Key{"other"}
		}
		exec(t, f.db, "INSERT INTO public.governance_cases(project_id,partition,action,context,expected) VALUES($1,$2,$3::jsonb,$4::jsonb,$5)", f.project, part, string(wire(t, req.action)), string(wire(t, scenario)), expected)
	}
	if code := change(server, signed.Token, string(proposed.Action), "evaluate", metadata.Digest, 1); code != 200 {
		t.Fatal("evaluate", code)
	}
	if code := change(server, signed.Token, string(proposed.Action), "promote", metadata.Digest, 1); code != 200 {
		t.Fatal("promote", code)
	}
	if code := change(server, signed.Token, string(proposed.Action), "promote", metadata.Digest, 1); code != 409 {
		t.Fatal("stale promotion", code)
	}
	next := f
	next.action.IdempotencyKey = "post_promotion"
	if denied := next.submit(t); denied.Code != 403 {
		t.Fatal("active policy ignored", denied.Code, denied.Body.String())
	}
	var history c.UUID
	must(t, f.db.QueryRow("SELECT id FROM public.governance_history WHERE project_id=$1 AND generation=2", f.project).Scan(&history))
	if code := change(server, signed.Token, string(history), "rollback", base.Engine.Digest(), 2); code != 200 {
		t.Fatal("rollback", code)
	}
	next.action.IdempotencyKey = "after_rollback"
	if ok := next.submit(t); ok.Code != 200 {
		t.Fatal("restored policy failed", ok.Code, ok.Body.String())
	}
	current, err = governance.Active(ctx, f.db, f.project, false)
	must(t, err)
	if current.ID != base.ID || current.Generation != 3 {
		t.Fatal("wrong rollback revision")
	}
}
