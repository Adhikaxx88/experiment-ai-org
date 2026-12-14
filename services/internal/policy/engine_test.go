package policy

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"reflect"
	"sort"
	"strings"
	"sync"
	"testing"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

const (
	projectID contracts.UUID = "10000000-0000-0000-0000-000000000001"
	runID contracts.UUID = "10000000-0000-0000-0000-000000000002"
	taskID contracts.UUID = "10000000-0000-0000-0000-000000000003"
	actionID contracts.UUID = "10000000-0000-0000-0000-000000000004"
)

func ptr[T any](v T) *T { return &v }

func fixture(t *testing.T) []byte {
	t.Helper()
	b, err := os.ReadFile("../../../policies/procurement-sim-v1.yaml")
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func load(t *testing.T, b []byte) *Engine {
	t.Helper()
	e, err := Load(b)
	if err != nil {
		t.Fatal(err)
	}
	return e
}

func marshal(t *testing.T, v any) []byte {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func request(amount int64) contracts.ActionRequest {
	return contracts.ActionRequest{
		SchemaVersion: contracts.Version1_0, RunID: runID, TaskID: taskID,
		Actor: "buyer-1", Tool: "create_order", Resource: "store.approved.simulation",
		Args: contracts.Arguments{InputRefs: []contracts.Key{"quote-1"}, AmountCents: amount},
		IdempotencyKey: "request-1",
	}
}

func trusted(e *Engine, a contracts.ActionRequest) Context {
	return Context{
		ProjectID: projectID, RunID: a.RunID, TaskID: a.TaskID, Actor: a.Actor,
		Role: "procurement", Tool: a.Tool, Resource: a.Resource,
		RegistryApproved: ptr(true), TaskReady: ptr(true), RunStatus: contracts.RunStatusRunning,
		PolicyVersion: e.Version(), PolicySHA256: e.Digest(), Risk: contracts.RiskConsequential,
		ScopeResources: []contracts.Key{"store.approved.simulation"}, Currency: "USD",
		QuotedAmountCents: ptr(a.Args.AmountCents), RemainingBusinessCents: ptr(int64(100000)),
	}
}

func expect(t *testing.T, e *Engine, a []byte, c Context, verdict contracts.Verdict, reason string) contracts.Decision {
	t.Helper()
	d, err := e.Evaluate(actionID, a, c)
	if err != nil || d.Verdict != verdict || d.ActionID != actionID || d.PolicyVersion != e.Version() {
		t.Fatalf("decision = %+v, err = %v; want %s", d, err, verdict)
	}
	if reason != "" && !strings.HasPrefix(string(d.Reason), reason) {
		t.Fatalf("reason = %q, want %q", d.Reason, reason)
	}
	if err := contracts.Validate("Decision", marshal(t, d)); err != nil {
		t.Fatalf("v1 Decision rejected: %v", err)
	}
	if !sort.SliceIsSorted(d.Obligations, func(i, j int) bool { return d.Obligations[i] < d.Obligations[j] }) {
		t.Fatalf("obligations not sorted: %v", d.Obligations)
	}
	found := map[contracts.Key]bool{}
	for _, o := range d.Obligations {
		if found[o] {
			t.Fatalf("duplicate obligation: %s", o)
		}
		found[o] = true
	}
	if !found["record_evidence"] || (verdict == contracts.VerdictRequireApproval && !found["qualified_approval"]) {
		t.Fatalf("missing mandatory obligation: %v", d.Obligations)
	}
	return d
}

func TestSimulatedPurchaseBoundaries(t *testing.T) {
	e := load(t, fixture(t))
	for _, tc := range []struct {
		cents int64
		want contracts.Verdict
	}{
		{0, contracts.VerdictAllow}, {40000, contracts.VerdictAllow},
		{50000, contracts.VerdictAllow}, {50001, contracts.VerdictRequireApproval},
		{50100, contracts.VerdictRequireApproval}, {80000, contracts.VerdictRequireApproval},
		{90000, contracts.VerdictRequireApproval}, {90001, contracts.VerdictDeny},
		{90100, contracts.VerdictDeny},
	} {
		t.Run(fmt.Sprint(tc.cents), func(t *testing.T) {
			a := request(tc.cents)
			expect(t, e, marshal(t, a), trusted(e, a), tc.want, "")
		})
	}
}

func TestTrustedContextFailsClosed(t *testing.T) {
	e := load(t, fixture(t))
	a := request(40000)
	for _, tc := range []struct {
		name string
		change func(*Context)
		reason string
	}{
		{"missing project", func(c *Context) { c.ProjectID = "" }, "invalid_or_missing_context"},
		{"missing role", func(c *Context) { c.Role = "" }, "invalid_or_missing_context"},
		{"wrong role", func(c *Context) { c.Role = "viewer" }, "no_matching_rule"},
		{"wrong actor", func(c *Context) { c.Actor = "buyer-2" }, "context_binding_mismatch"},
		{"wrong run", func(c *Context) { c.RunID = projectID }, "context_binding_mismatch"},
		{"wrong task", func(c *Context) { c.TaskID = projectID }, "context_binding_mismatch"},
		{"wrong tool", func(c *Context) { c.Tool = "unknown" }, "context_binding_mismatch"},
		{"wrong resource", func(c *Context) { c.Resource = "other" }, "context_binding_mismatch"},
		{"wrong quote", func(c *Context) { c.QuotedAmountCents = ptr(int64(39999)) }, "context_binding_mismatch"},
		{"missing quote", func(c *Context) { c.QuotedAmountCents = nil }, "invalid_or_missing_context"},
		{"missing registry", func(c *Context) { c.RegistryApproved = nil }, "invalid_or_missing_context"},
		{"unapproved registry", func(c *Context) { c.RegistryApproved = ptr(false) }, "resource_or_registry_not_approved"},
		{"missing scope", func(c *Context) { c.ScopeResources = nil }, "resource_or_registry_not_approved"},
		{"wrong scope", func(c *Context) { c.ScopeResources = []contracts.Key{"other"} }, "resource_or_registry_not_approved"},
		{"invalid scope", func(c *Context) { c.ScopeResources = append(c.ScopeResources, "bad key") }, "resource_or_registry_not_approved"},
		{"duplicate scope", func(c *Context) { c.ScopeResources = append(c.ScopeResources, c.Resource) }, "resource_or_registry_not_approved"},
		{"missing state", func(c *Context) { c.RunStatus = "" }, "state_not_ready"},
		{"stopping", func(c *Context) { c.RunStatus = contracts.RunStatusStopping }, "state_not_ready"},
		{"missing task state", func(c *Context) { c.TaskReady = nil }, "invalid_or_missing_context"},
		{"task not ready", func(c *Context) { c.TaskReady = ptr(false) }, "state_not_ready"},
		{"wrong currency", func(c *Context) { c.Currency = "IDR" }, "invalid_or_missing_context"},
		{"missing remaining amount", func(c *Context) { c.RemainingBusinessCents = nil }, "invalid_or_missing_context"},
		{"negative remaining amount", func(c *Context) { c.RemainingBusinessCents = ptr(int64(-1)) }, "invalid_or_missing_context"},
		{"remaining amount exceeded", func(c *Context) { c.RemainingBusinessCents = ptr(int64(39999)) }, "business_limit_exceeded"},
		{"unknown risk", func(c *Context) { c.Risk = "low" }, "invalid_or_missing_context"},
		{"missing version", func(c *Context) { c.PolicyVersion = "" }, "policy_version_or_digest_mismatch"},
		{"wrong digest", func(c *Context) { c.PolicySHA256 = "fake" }, "policy_version_or_digest_mismatch"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c := trusted(e, a)
			tc.change(&c)
			expect(t, e, marshal(t, a), c, contracts.VerdictDeny, tc.reason)
		})
	}
	other := a
	other.Resource = "store.unapproved"
	c := trusted(e, other)
	c.ScopeResources = []contracts.Key{other.Resource}
	expect(t, e, marshal(t, other), c, contracts.VerdictDeny, "no_matching_rule")
}

func TestMalformedWireAndUnavailablePolicy(t *testing.T) {
	e := load(t, fixture(t))
	a := request(40000)
	raw := marshal(t, a)
	for i, bad := range [][]byte{
		nil, []byte("null"), []byte("{}"), append(append([]byte{}, raw...), []byte(" {}")...),
		bytes.Replace(raw, []byte(`"amount_cents":40000`), []byte(`"amount_cents":-1`), 1),
		bytes.Replace(raw, []byte(`"amount_cents":40000`), []byte(`"amount_cents":40000.5`), 1),
		bytes.Replace(raw, []byte(`"amount_cents":40000`), []byte(`"amount_cents":null`), 1),
		bytes.Replace(raw, []byte(`"amount_cents":40000`), []byte(`"amount_cents":0,"amount_cents":40000`), 1),
		bytes.Replace(raw, []byte(`,"amount_cents":40000`), nil, 1),
		bytes.Replace(raw, []byte(`"actor":"buyer-1"`), []byte(`"actor":"buyer-1","role":"procurement"`), 1),
		bytes.Repeat([]byte(" "), maxBytes+1),
	} {
		t.Run(fmt.Sprint(i), func(t *testing.T) {
			expect(t, e, bad, trusted(e, a), contracts.VerdictDeny, "invalid_action_request")
		})
	}
	var unavailable *Engine
	expect(t, unavailable, raw, trusted(e, a), contracts.VerdictDeny, "policy_unavailable")
	expect(t, &Engine{}, raw, trusted(e, a), contracts.VerdictDeny, "policy_unavailable")
	d, err := e.Evaluate("", raw, trusted(e, a))
	if !errors.Is(err, ErrInvalidActionID) || d.Verdict != contracts.VerdictDeny {
		t.Fatalf("invalid action id: %+v, %v", d, err)
	}
}

func TestRiskCanOnlyRestrict(t *testing.T) {
	e := load(t, fixture(t))
	a := request(40000)
	c := trusted(e, a)
	c.Risk = contracts.RiskStrategic
	expect(t, e, marshal(t, a), c, contracts.VerdictRequireApproval, "risk_autonomy_restriction")
	c.Risk = contracts.RiskExploratory
	expect(t, e, marshal(t, a), c, contracts.VerdictDeny, "no_matching_rule")
	read := request(0)
	read.Tool = "compare_prices"
	c = trusted(e, read)
	c.Risk = contracts.RiskExploratory
	expect(t, e, marshal(t, read), c, contracts.VerdictAllow, "matched_rule")
	over := request(90100)
	c = trusted(e, over)
	c.Risk = contracts.RiskRoutine
	expect(t, e, marshal(t, over), c, contracts.VerdictDeny, "deny_rule")
}

func parse(t *testing.T) definition {
	t.Helper()
	var p definition
	if err := json.Unmarshal(fixture(t), &p); err != nil {
		t.Fatal(err)
	}
	return p
}

func TestRuleConflictDenyAndObligationMerge(t *testing.T) {
	p := parse(t)
	overlap := p.Rules[0]
	overlap.ID = "duplicate-allow"
	overlap.Obligations = []contracts.Key{"verify_receipt", "log_quote"}
	p.Rules = append(p.Rules, overlap)
	e := load(t, marshal(t, p))
	a := request(40000)
	d := expect(t, e, marshal(t, a), trusted(e, a), contracts.VerdictAllow, "matched_rule")
	if !reflect.DeepEqual(d.Obligations, []contracts.Key{"log_quote", "record_evidence", "verify_receipt"}) {
		t.Fatalf("unexpected obligations %v", d.Obligations)
	}
	p.Rules[len(p.Rules)-1].Decision = contracts.VerdictRequireApproval
	e = load(t, marshal(t, p))
	expect(t, e, marshal(t, a), trusted(e, a), contracts.VerdictDeny, "conflicting_rules")
	deny := overlap
	deny.ID, deny.Decision = "last-deny", contracts.VerdictDeny
	p.Rules = append(p.Rules, deny)
	e = load(t, marshal(t, p))
	expect(t, e, marshal(t, a), trusted(e, a), contracts.VerdictDeny, "deny_rule")
	// Reordering rules cannot change decisions or conflict resolution.
	for i, j := 0, len(p.Rules)-1; i < j; i, j = i+1, j-1 {
		p.Rules[i], p.Rules[j] = p.Rules[j], p.Rules[i]
	}
	reordered := load(t, marshal(t, p))
	x := expect(t, e, marshal(t, a), trusted(e, a), contracts.VerdictDeny, "deny_rule")
	y := expect(t, reordered, marshal(t, a), trusted(reordered, a), contracts.VerdictDeny, "deny_rule")
	if !reflect.DeepEqual(x, y) {
		t.Fatalf("rule order changed decision")
	}
}

func TestVersionAndDigestPin(t *testing.T) {
	original := fixture(t)
	v1 := load(t, original)
	p := parse(t)
	p.Version = "procurement-sim-v2"
	p.Rules[0].Condition.Max = 39999
	p.Rules[1].Condition.Min = 40000
	v2 := load(t, marshal(t, p))
	a := request(40000)
	expect(t, v1, marshal(t, a), trusted(v1, a), contracts.VerdictAllow, "matched_rule")
	expect(t, v2, marshal(t, a), trusted(v1, a), contracts.VerdictDeny, "policy_version_or_digest_mismatch")
	expect(t, v2, marshal(t, a), trusted(v2, a), contracts.VerdictRequireApproval, "matched_rule")
	changed := load(t, append(append([]byte{}, original...), '\n'))
	if changed.Version() != v1.Version() || changed.Digest() == v1.Digest() {
		t.Fatal("digest must pin exact bytes, even at same version")
	}
	expect(t, changed, marshal(t, a), trusted(v1, a), contracts.VerdictDeny, "policy_version_or_digest_mismatch")
}

func TestStrictPolicyValidation(t *testing.T) {
	original := fixture(t)
	for _, tc := range []struct {
		name string
		change func(*definition)
	}{
		{"invalid version", func(p *definition) { p.Version = "" }},
		{"reserved version", func(p *definition) { p.Version = "unavailable" }},
		{"wrong schema", func(p *definition) { p.SchemaVersion = "2.0" }},
		{"default allow", func(p *definition) { p.Default = contracts.VerdictAllow }},
		{"missing risk", func(p *definition) { delete(p.Risk, contracts.RiskRoutine) }},
		{"invalid risk verdict", func(p *definition) { p.Risk[contracts.RiskRoutine] = "MAYBE" }},
		{"unsafe strategic", func(p *definition) { p.Risk[contracts.RiskStrategic] = contracts.VerdictAllow }},
		{"nonmonotonic risk", func(p *definition) { p.Risk[contracts.RiskRoutine] = contracts.VerdictDeny }},
		{"duplicate rule", func(p *definition) { p.Rules = append(p.Rules, p.Rules[0]) }},
		{"empty role", func(p *definition) { p.Rules[0].Subject.Role = "" }},
		{"empty actor", func(p *definition) { p.Rules[0].Subject.Actor = ptr(contracts.Key("")) }},
		{"wildcard resource", func(p *definition) { p.Rules[0].Resource = "*" }},
		{"negative amount", func(p *definition) { p.Rules[0].Condition.Min = -1 }},
		{"reversed range", func(p *definition) { p.Rules[0].Condition.Min = 50001 }},
		{"unsafe amount", func(p *definition) { p.Rules[0].Condition.Max = maxCents+1 }},
		{"unknown currency", func(p *definition) { p.Rules[0].Condition.Currency = "EUR" }},
		{"missing rule risks", func(p *definition) { p.Rules[0].Condition.Risks = nil }},
		{"duplicate rule risks", func(p *definition) { p.Rules[0].Condition.Risks = []contracts.Risk{contracts.RiskRoutine, contracts.RiskRoutine} }},
		{"unknown rule risk", func(p *definition) { p.Rules[0].Condition.Risks = []contracts.Risk{"low"} }},
		{"duplicate obligation", func(p *definition) { p.Rules[0].Obligations = []contracts.Key{"x", "x"} }},
		{"approval on allow", func(p *definition) { p.Rules[0].Obligations = []contracts.Key{"qualified_approval"} }},
		{"bad decision", func(p *definition) { p.Rules[0].Decision = "MAYBE" }},
		{"null obligations", func(p *definition) { p.Rules[0].Obligations = nil }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			p := parse(t)
			tc.change(&p)
			if e, err := Load(marshal(t, p)); e != nil || !errors.Is(err, ErrInvalidPolicy) {
				t.Fatalf("accepted invalid policy: %v %v", e, err)
			}
		})
	}
	for i, raw := range [][]byte{
		nil, []byte("schema_version: 1.0"), []byte("{}"),
		append([]byte("{\"extra\":0,"), original[1:]...),
		bytes.Replace(original, []byte(`"version":`), []byte(`"version":"other","version":`), 1),
		bytes.Replace(original, []byte(`"min_amount_cents": 0`), []byte(`"min_amount_cents":null`), 1),
		bytes.Replace(original, []byte(`"min_amount_cents": 0`), []byte(`"Min_amount_cents":0`), 1),
		bytes.Replace(original, []byte(`"min_amount_cents": 0`), []byte(`"min_amount_cents":0.5`), 1),
		bytes.Replace(original, []byte(`"role": "procurement"`), []byte(`"role":"viewer","role":"procurement"`), 1),
		bytes.Repeat([]byte(" "), maxBytes+1),
	} {
		t.Run(fmt.Sprint(i), func(t *testing.T) {
			if e, err := Load(raw); e != nil || !errors.Is(err, ErrInvalidPolicy) {
				t.Fatalf("accepted malformed policy: %v %v", e, err)
			}
		})
	}
}

func TestActorBindingAndConcurrentImmutableEvaluation(t *testing.T) {
	p := parse(t)
	p.Rules[0].Subject.Actor = ptr(contracts.Key("buyer-1"))
	raw := marshal(t, p)
	e := load(t, raw)
	for i := range raw {
		raw[i] = ' '
	}
	a := request(40000)
	c := trusted(e, a)
	wire := marshal(t, a)
	want := expect(t, e, wire, c, contracts.VerdictAllow, "matched_rule")
	other := a
	other.Actor = "buyer-2"
	expect(t, e, marshal(t, other), trusted(e, other), contracts.VerdictDeny, "no_matching_rule")
	var wg sync.WaitGroup
	for i := 0; i < 32; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 20; j++ {
				d, err := e.Evaluate(actionID, wire, c)
				if err != nil || !reflect.DeepEqual(d, want) {
					t.Errorf("non-deterministic result: %+v %v", d, err)
					return
				}
			}
		}()
	}
	wg.Wait()
}

// Check the published schema's object boundaries against the Go decoder's
// field names. Full runtime acceptance is independently exercised above.
func TestPolicySchemaShape(t *testing.T) {
	raw, err := os.ReadFile("../../../contracts/policy.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	type objectSchema struct {
		Properties map[string]json.RawMessage `json:"properties"`
		Required []string `json:"required"`
		AdditionalProperties *bool `json:"additionalProperties"`
	}
	var s struct {
		objectSchema
		Schema string `json:"$schema"`
		Defs map[string]json.RawMessage `json:"$defs"`
	}
	if err := json.Unmarshal(raw, &s); err != nil {
		t.Fatal(err)
	}
	if s.Schema != "https://json-schema.org/draft/2020-12/schema" {
		t.Fatal("wrong schema draft")
	}
	check := func(obj objectSchema, typ reflect.Type) {
		t.Helper()
		want, required := []string{}, []string{}
		for i := 0; i < typ.NumField(); i++ {
			parts := strings.Split(typ.Field(i).Tag.Get("json"), ",")
			want = append(want, parts[0])
			if len(parts) == 1 {
				required = append(required, parts[0])
			}
		}
		got := []string{}
		for k := range obj.Properties {
			got = append(got, k)
		}
		sort.Strings(got)
		sort.Strings(want)
		sort.Strings(required)
		sort.Strings(obj.Required)
		if obj.AdditionalProperties == nil || *obj.AdditionalProperties ||
			!reflect.DeepEqual(got, want) || !reflect.DeepEqual(obj.Required, required) {
			t.Fatalf("schema mismatch for %v: got %v required %v", typ, got, obj.Required)
		}
	}
	check(s.objectSchema, reflect.TypeOf(definition{}))
	for key, typ := range map[string]reflect.Type{
		"Rule": reflect.TypeOf(rule{}), "Subject": reflect.TypeOf(subject{}), "Condition": reflect.TypeOf(condition{}),
	} {
		var obj objectSchema
		if err := json.Unmarshal(s.Defs[key], &obj); err != nil {
			t.Fatal(err)
		}
		check(obj, typ)
	}
}
