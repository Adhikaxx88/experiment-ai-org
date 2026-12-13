package providers

import (
	"bytes"
	"encoding/json"
	"math/big"
	"strconv"
	"strings"
)

// A deliberately bounded, strict subset of JSON Schema for Codex structured
// output. Unknown keywords are rejected instead of silently ignored. The
// gateway validates the final message independently of the CLI.
type schema struct {
	Type                 string             `json:"type"`
	Description          string             `json:"description,omitempty"`
	Properties           map[string]*schema `json:"properties,omitempty"`
	Required             []string           `json:"required,omitempty"`
	AdditionalProperties *bool              `json:"additionalProperties,omitempty"`
	Items                *schema            `json:"items,omitempty"`
}

func parseSchema(data []byte) (*schema, []byte, bool) {
	if !strictJSON(data) {
		return nil, nil, false
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	var s *schema
	if d.Decode(&s) != nil || s == nil || s.Type != "object" || !s.valid(0) {
		return nil, nil, false
	}
	// Normalize using the original JSON value so empty properties/required
	// arrays are not omitted by struct tags.
	var v any
	d = json.NewDecoder(bytes.NewReader(data))
	d.UseNumber()
	if d.Decode(&v) != nil {
		return nil, nil, false
	}
	b, e := json.Marshal(v)
	return s, b, e == nil
}
func (s *schema) valid(depth int) bool {
	if s == nil || depth > 16 {
		return false
	}
	switch s.Type {
	case "object":
		if s.Properties == nil || s.Required == nil || s.AdditionalProperties == nil || *s.AdditionalProperties || s.Items != nil || len(s.Properties) > 128 || len(s.Required) != len(s.Properties) {
			return false
		}
		seen := map[string]bool{}
		for _, k := range s.Required {
			p, ok := s.Properties[k]
			if !ok || seen[k] || !p.valid(depth+1) {
				return false
			}
			seen[k] = true
		}
		return true
	case "array":
		return s.Properties == nil && s.Required == nil && s.AdditionalProperties == nil && s.Items.valid(depth+1)
	case "string", "number", "integer", "boolean", "null":
		return s.Properties == nil && s.Required == nil && s.AdditionalProperties == nil && s.Items == nil
	default:
		return false
	}
}
func (s *schema) matches(v any) bool {
	switch s.Type {
	case "object":
		m, ok := v.(map[string]any)
		if !ok || len(m) != len(s.Properties) {
			return false
		}
		for k, p := range s.Properties {
			x, ok := m[k]
			if !ok || !p.matches(x) {
				return false
			}
		}
		return true
	case "array":
		a, ok := v.([]any)
		if !ok {
			return false
		}
		for _, x := range a {
			if !s.Items.matches(x) {
				return false
			}
		}
		return true
	case "string":
		_, ok := v.(string)
		return ok
	case "boolean":
		_, ok := v.(bool)
		return ok
	case "number":
		_, ok := v.(json.Number)
		return ok
	case "integer":
		n, ok := v.(json.Number)
		if !ok || len(n) > 128 {
			return false
		}
		lex := string(n)
		if i := strings.IndexAny(lex, "eE"); i >= 0 {
			exp, e := strconv.Atoi(lex[i+1:])
			if e != nil || exp > 1024 || exp < -1024 {
				return false
			}
		}
		r, ok := new(big.Rat).SetString(lex)
		return ok && r.IsInt()
	case "null":
		return v == nil
	}
	return false
}
func validateOutput(s *schema, text string) bool {
	b := []byte(text)
	if !strictJSON(b) {
		return false
	}
	d := json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	var v any
	return d.Decode(&v) == nil && s.matches(v)
}
