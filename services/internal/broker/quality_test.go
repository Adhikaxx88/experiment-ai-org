package broker

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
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
	f := setupOperation(t, 0, "quality")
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
	for _, op := range []string{"quality.verify", "quality.release"} {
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
			t.Fatal(resp.Code, resp.Body.String())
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
}
