// Package contracts validates v1 public wire records before decoding into types.
package contracts

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"
	"math/big"
	"reflect"
	"regexp"
	"slices"
	"strings"
	"unicode/utf8"
)

//go:embed contracts.schema.json
var data []byte

type rule struct {
	Ref                                      string `json:"$ref"`
	Type                                     string
	Properties                               map[string]*rule
	Items                                    *rule
	Enum                                     []string
	Pattern                                  string
	MinItems, MaxItems, MinLength, MaxLength int
	Minimum, Maximum                         int64
}

var schema struct {
	Defs map[string]*rule `json:"$defs"`
}
var boundedExponent = regexp.MustCompile(`^-?[0-9]+(\.[0-9]+)?([Ee][+-]?[0-9]{1,3})?$`)

var ErrInvalid = errors.New("invalid Nusa v1 contract")

func init() {
	if err := json.Unmarshal(data, &schema); err != nil {
		panic(err)
	}
}

func (r *rule) matches(value any) bool {
	if r == nil {
		return false
	}
	if r.Ref != "" {
		return schema.Defs[strings.TrimPrefix(r.Ref, "#/$defs/")].matches(value)
	}
	switch r.Type {
	case "object":
		m, ok := value.(map[string]any)
		if !ok || len(m) != len(r.Properties) {
			return false
		}
		for k, v := range m {
			if !r.Properties[k].matches(v) {
				return false
			}
		}
		return true
	case "array":
		a, ok := value.([]any)
		if !ok || len(a) < r.MinItems || len(a) > r.MaxItems {
			return false
		}
		for _, v := range a {
			if !r.Items.matches(v) {
				return false
			}
		}
		return true
	case "string":
		s, ok := value.(string)
		if !ok {
			return false
		}
		if len(r.Enum) > 0 {
			return slices.Contains(r.Enum, s)
		}
		if r.Pattern != "" {
			ok, _ := regexp.MatchString(r.Pattern, s)
			return ok
		}
		n := utf8.RuneCountInString(s)
		return n >= r.MinLength && n <= r.MaxLength
	case "integer":
		n, ok := value.(json.Number)
		if !ok {
			return false
		}
		i, err := n.Int64()
		return err == nil && i >= r.Minimum && i <= r.Maximum
	}
	return false
}

// read consumes a single value, rejecting duplicate object members before
// encoding/json can silently merge two different interpretations of a record.
func read(d *json.Decoder, depth int) (any, error) {
	if depth > 8 {
		return nil, ErrInvalid
	}
	t, err := d.Token()
	if err != nil {
		return nil, ErrInvalid
	}
	switch t {
	case json.Delim('{'):
		m := map[string]any{}
		for d.More() {
			k, err := d.Token()
			key, ok := k.(string)
			if err != nil || !ok {
				return nil, ErrInvalid
			}
			if _, exists := m[key]; exists {
				return nil, ErrInvalid
			}
			m[key], err = read(d, depth+1)
			if err != nil {
				return nil, err
			}
		}
		_, err = d.Token()
		return m, err
	case json.Delim('['):
		a := []any{}
		for d.More() {
			v, err := read(d, depth+1)
			if err != nil {
				return nil, err
			}
			a = append(a, v)
		}
		_, err = d.Token()
		return a, err
	}
	if n, ok := t.(json.Number); ok {
		if len(n) > 64 || !boundedExponent.MatchString(n.String()) {
			return nil, ErrInvalid
		}
		// JSON Schema treats 1.0 as an integer. Normalize without rounding.
		rat, ok := new(big.Rat).SetString(n.String())
		if !ok || !rat.IsInt() || !rat.Num().IsInt64() {
			return nil, ErrInvalid
		}
		return json.Number(rat.Num().String()), nil
	}
	return t, nil
}

func Validate(name string, raw []byte) error {
	_, err := parse(name, raw)
	return err
}

func parse(name string, raw []byte) (any, error) {
	if !utf8.Valid(raw) || !json.Valid(raw) {
		return nil, ErrInvalid
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	v, err := read(d, 0)
	if err != nil || !schema.Defs[name].matches(v) {
		return nil, ErrInvalid
	}
	return v, nil
}

type Record interface {
	Case | Run | Task | ActionRequest | Decision
}

func Decode[T Record](raw []byte) (T, error) {
	var out T
	v, err := parse(reflect.TypeFor[T]().Name(), raw)
	if err != nil {
		return out, err
	}
	b, err := json.Marshal(v)
	if err != nil {
		return out, err
	}
	err = json.Unmarshal(b, &out)
	return out, err
}
