// Package policy evaluates versioned, trusted policy snapshots without side effects.
// It does not authenticate agents, grant credentials, persist approvals or dispatch tools.
package policy

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"sort"
	"unicode/utf8"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

const (
	maxBytes = 64 * 1024
	maxCents int64 = 9007199254740991
	maxRules = 128
)

var (
	ErrInvalidPolicy = errors.New("invalid policy definition")
	ErrInvalidActionID = errors.New("invalid action id; decision must not be persisted")
	keyPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$`)
	uuidPattern = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
)

type subject struct {
	Role contracts.Key `json:"role"`
	Actor *contracts.Key `json:"actor,omitempty"`
}

type condition struct {
	Currency string `json:"currency"`
	Min int64 `json:"min_amount_cents"`
	Max int64 `json:"max_amount_cents"`
	Risks []contracts.Risk `json:"risks"`
}

type rule struct {
	ID contracts.Key `json:"id"`
	Subject subject `json:"subject"`
	Action contracts.Key `json:"action"`
	Resource contracts.Key `json:"resource"`
	Condition condition `json:"condition"`
	Decision contracts.Verdict `json:"decision"`
	Obligations []contracts.Key `json:"obligations"`
}

type definition struct {
	SchemaVersion contracts.Version `json:"schema_version"`
	Version contracts.Key `json:"version"`
	Default contracts.Verdict `json:"default_decision"`
	Risk map[contracts.Risk]contracts.Verdict `json:"risk_autonomy"`
	Rules []rule `json:"rules"`
}

// Engine is immutable after Load; it is safe for concurrent evaluations.
// The caller must supply the trusted expected version and digest, not values
// originating in an ActionRequest, prompt, or other untrusted input.
type Engine struct {
	p definition
	digest string
}

func (e *Engine) Version() contracts.Key {
	if e == nil || e.digest == "" {
		return "unavailable"
	}
	return e.p.Version
}

func (e *Engine) Digest() string {
	if e == nil {
		return ""
	}
	return e.digest
}

// Context must be assembled from trusted registry, case, run and task state,
// and an independently resolved quote. The future Broker owns that boundary.
// Pointers distinguish absent values from false or zero. No model can set them.
type Context struct {
	ProjectID contracts.UUID
	RunID contracts.UUID
	TaskID contracts.UUID
	Actor contracts.Key
	Role contracts.Key
	Tool contracts.Key
	Resource contracts.Key
	RegistryApproved *bool
	TaskReady *bool
	RunStatus contracts.RunStatus
	PolicyVersion contracts.Key
	PolicySHA256 string
	Risk contracts.Risk
	ScopeResources []contracts.Key
	Currency string
	QuotedAmountCents *int64
	RemainingBusinessCents *int64
}

func level(v contracts.Verdict) int {
	switch v {
	case contracts.VerdictAllow:
		return 0
	case contracts.VerdictRequireApproval:
		return 1
	case contracts.VerdictDeny:
		return 2
	default:
		return -1
	}
}

func validKey(v contracts.Key) bool { return keyPattern.MatchString(string(v)) }
func validUUID(v contracts.UUID) bool { return uuidPattern.MatchString(string(v)) }
func validAmount(n int64) bool { return n >= 0 && n <= maxCents }

// strictJSON rejects duplicate keys, excessive depth and non-JSON YAML
// constructs before decoding. JSON is the intentionally supported YAML 1.2
// subset; no aliases, tags, expressions or implicit scalar conversions.
func strictJSON(raw []byte) bool {
	if len(raw) == 0 || len(raw) > maxBytes || !utf8.Valid(raw) || !json.Valid(raw) {
		return false
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	var walk func(int) bool
	walk = func(depth int) bool {
		if depth > 12 {
			return false
		}
		t, err := d.Token()
		if err != nil {
			return false
		}
		switch t {
		case json.Delim('{'):
			seen := map[string]bool{}
			for d.More() {
				k, err := d.Token()
				name, ok := k.(string)
				if err != nil || !ok || seen[name] {
					return false
				}
				seen[name] = true
				if !walk(depth+1) {
					return false
				}
			}
			end, err := d.Token()
			return err == nil && end == json.Delim('}')
		case json.Delim('['):
			for d.More() {
				if !walk(depth+1) {
					return false
				}
			}
			end, err := d.Token()
			return err == nil && end == json.Delim(']')
		case json.Delim('}'), json.Delim(']'):
			return false
		default:
			return true
		}
	}
	return walk(0)
}

// object checks exact field names (encoding/json struct matching alone
// accepts case-insensitive field names) and rejects null at these boundaries.
func object(raw []byte, required, optional []string) (map[string]json.RawMessage, bool) {
	var m map[string]json.RawMessage
	if json.Unmarshal(raw, &m) != nil || m == nil {
		return nil, false
	}
	allowed := map[string]bool{}
	for _, k := range required {
		allowed[k] = true
		if _, ok := m[k]; !ok {
			return nil, false
		}
	}
	for _, k := range optional {
		allowed[k] = true
	}
	for k, v := range m {
		if !allowed[k] || bytes.Equal(bytes.TrimSpace(v), []byte("null")) {
			return nil, false
		}
	}
	return m, true
}

func shape(raw []byte) bool {
	m, ok := object(raw, []string{"schema_version", "version", "default_decision", "risk_autonomy", "rules"}, nil)
	if !ok {
		return false
	}
	if _, ok := object(m["risk_autonomy"], []string{"routine", "exploratory", "consequential", "strategic"}, nil); !ok {
		return false
	}
	var rules []json.RawMessage
	if json.Unmarshal(m["rules"], &rules) != nil || len(rules) == 0 || len(rules) > maxRules {
		return false
	}
	for _, rawRule := range rules {
		r, ok := object(rawRule, []string{"id", "subject", "action", "resource", "condition", "decision", "obligations"}, nil)
		if !ok {
			return false
		}
		if _, ok := object(r["subject"], []string{"role"}, []string{"actor"}); !ok {
			return false
		}
		if _, ok := object(r["condition"], []string{"currency", "min_amount_cents", "max_amount_cents", "risks"}, nil); !ok {
			return false
		}
		// Reject null items (which would otherwise decode as empty strings).
		var obligations []json.RawMessage
		if json.Unmarshal(r["obligations"], &obligations) != nil || obligations == nil || len(obligations) > 126 {
			return false
		}
		for _, v := range obligations {
			if bytes.Equal(bytes.TrimSpace(v), []byte("null")) {
				return false
			}
		}
	}
	return true
}

// Load validates all rules before creating an immutable snapshot. Invalid
// configurations never produce a partially functioning engine.
func Load(raw []byte) (*Engine, error) {
	if !strictJSON(raw) || !shape(raw) {
		return nil, ErrInvalidPolicy
	}
	var p definition
	if json.Unmarshal(raw, &p) != nil || p.SchemaVersion != contracts.Version1_0 ||
		!validKey(p.Version) || p.Version == "unavailable" || p.Default != contracts.VerdictDeny {
		return nil, ErrInvalidPolicy
	}
	prev := 0
	for _, risk := range []contracts.Risk{contracts.RiskRoutine, contracts.RiskExploratory, contracts.RiskConsequential, contracts.RiskStrategic} {
		n := level(p.Risk[risk])
		if n < prev {
			return nil, ErrInvalidPolicy
		}
		prev = n
	}
	if level(p.Risk[contracts.RiskStrategic]) < 1 {
		return nil, ErrInvalidPolicy
	}
	seen := map[contracts.Key]bool{}
	for _, r := range p.Rules {
		if !validKey(r.ID) || seen[r.ID] || !validKey(r.Subject.Role) ||
			(r.Subject.Actor != nil && !validKey(*r.Subject.Actor)) ||
			!validKey(r.Action) || !validKey(r.Resource) || r.Condition.Currency != "USD" ||
			!validAmount(r.Condition.Min) || !validAmount(r.Condition.Max) ||
			r.Condition.Min > r.Condition.Max || level(r.Decision) < 0 {
			return nil, ErrInvalidPolicy
		}
		seen[r.ID] = true
		if len(r.Condition.Risks) == 0 || len(r.Condition.Risks) > 4 {
			return nil, ErrInvalidPolicy
		}
		risks := map[contracts.Risk]bool{}
		for _, risk := range r.Condition.Risks {
			if _, ok := p.Risk[risk]; !ok || risks[risk] {
				return nil, ErrInvalidPolicy
			}
			risks[risk] = true
		}
		obligations := map[contracts.Key]bool{}
		for _, o := range r.Obligations {
			if !validKey(o) || obligations[o] || (o == "qualified_approval" && r.Decision == contracts.VerdictAllow) {
				return nil, ErrInvalidPolicy
			}
			obligations[o] = true
		}
	}
	sort.Slice(p.Rules, func(i, j int) bool { return p.Rules[i].ID < p.Rules[j].ID })
	sum := sha256.Sum256(raw)
	return &Engine{p: p, digest: hex.EncodeToString(sum[:])}, nil
}

func decision(id contracts.UUID, version contracts.Key, verdict contracts.Verdict, reason string, extra []contracts.Key) contracts.Decision {
	set := map[contracts.Key]bool{"record_evidence": true}
	for _, x := range extra {
		set[x] = true
	}
	if verdict == contracts.VerdictRequireApproval {
		set["qualified_approval"] = true
	}
	if len(set) > 128 {
		verdict, reason = contracts.VerdictDeny, "obligations_overflow"
		set = map[contracts.Key]bool{"record_evidence": true}
	}
	obs := make([]contracts.Key, 0, len(set))
	for x := range set {
		obs = append(obs, x)
	}
	sort.Slice(obs, func(i, j int) bool { return obs[i] < obs[j] })
	return contracts.Decision{
		SchemaVersion: contracts.Version1_0,
		ActionID: id, Verdict: verdict, Reason: contracts.Text(reason),
		PolicyVersion: version, Obligations: obs,
	}
}

func (e *Engine) deny(id contracts.UUID, reason string) contracts.Decision {
	return decision(id, e.Version(), contracts.VerdictDeny, reason, nil)
}

func scopeContains(resources []contracts.Key, target contracts.Key) bool {
	if len(resources) == 0 || len(resources) > 128 {
		return false
	}
	seen := map[contracts.Key]bool{}
	for _, r := range resources {
		if !validKey(r) || seen[r] {
			return false
		}
		seen[r] = true
	}
	return seen[target]
}

func riskContains(risks []contracts.Risk, target contracts.Risk) bool {
	for _, risk := range risks {
		if risk == target {
			return true
		}
	}
	return false
}

// Evaluate consumes the existing v1 wire contract, plus a trusted snapshot.
// A nil/zero engine, stale version/digest, unknown input, or conflict denies.
// It never interprets an approval as permission or performs a dispatch.
func (e *Engine) Evaluate(id contracts.UUID, raw []byte, c Context) (contracts.Decision, error) {
	if !validUUID(id) {
		return e.deny(id, "invalid_action_id"), ErrInvalidActionID
	}
	if e == nil || e.digest == "" {
		return e.deny(id, "policy_unavailable"), nil
	}
	if len(raw) == 0 || len(raw) > maxBytes {
		return e.deny(id, "invalid_action_request"), nil
	}
	a, err := contracts.Decode[contracts.ActionRequest](raw)
	if err != nil {
		return e.deny(id, "invalid_action_request"), nil
	}
	if c.PolicyVersion != e.Version() || c.PolicySHA256 != e.Digest() {
		return e.deny(id, "policy_version_or_digest_mismatch"), nil
	}
	risk, ok := e.p.Risk[c.Risk]
	if !ok || !validUUID(c.ProjectID) || !validUUID(c.RunID) || !validUUID(c.TaskID) ||
		!validKey(c.Actor) || !validKey(c.Role) || !validKey(c.Tool) || !validKey(c.Resource) ||
		c.RegistryApproved == nil || c.TaskReady == nil || c.QuotedAmountCents == nil ||
		c.RemainingBusinessCents == nil || c.Currency != "USD" ||
		!validAmount(*c.QuotedAmountCents) || !validAmount(*c.RemainingBusinessCents) {
		return e.deny(id, "invalid_or_missing_context"), nil
	}
	if c.RunID != a.RunID || c.TaskID != a.TaskID || c.Actor != a.Actor ||
		c.Tool != a.Tool || c.Resource != a.Resource || *c.QuotedAmountCents != a.Args.AmountCents {
		return e.deny(id, "context_binding_mismatch"), nil
	}
	if !*c.RegistryApproved || !scopeContains(c.ScopeResources, a.Resource) {
		return e.deny(id, "resource_or_registry_not_approved"), nil
	}
	if c.RunStatus != contracts.RunStatusRunning || !*c.TaskReady {
		return e.deny(id, "state_not_ready"), nil
	}
	if a.Args.AmountCents > *c.RemainingBusinessCents {
		return e.deny(id, "business_limit_exceeded"), nil
	}
	var matched contracts.Verdict
	var first contracts.Key
	var obligations []contracts.Key
	conflict := false
	for _, r := range e.p.Rules {
		if r.Subject.Role != c.Role || (r.Subject.Actor != nil && *r.Subject.Actor != a.Actor) ||
			r.Action != a.Tool || r.Resource != a.Resource || r.Condition.Currency != c.Currency ||
			!riskContains(r.Condition.Risks, c.Risk) ||
			a.Args.AmountCents < r.Condition.Min || a.Args.AmountCents > r.Condition.Max {
			continue
		}
		if r.Decision == contracts.VerdictDeny {
			return e.deny(id, fmt.Sprintf("deny_rule:%s", r.ID)), nil
		}
		if matched == "" {
			matched, first = r.Decision, r.ID
		} else if matched != r.Decision {
			conflict = true
		}
		obligations = append(obligations, r.Obligations...)
	}
	if conflict {
		return e.deny(id, "conflicting_rules"), nil
	}
	if matched == "" {
		return e.deny(id, "no_matching_rule"), nil
	}
	reason := fmt.Sprintf("matched_rule:%s", first)
	if level(risk) > level(matched) {
		matched = risk
		reason = "risk_autonomy_restriction"
	}
	if matched == contracts.VerdictDeny {
		return e.deny(id, reason), nil
	}
	return decision(id, e.Version(), matched, reason, obligations), nil
}
