// Package sandbox implements the bounded tools available to the sandbox runner.
package sandbox

import (
	"encoding/json"
	"errors"
	"fmt"
	"go/format"
	"io"
	"strings"
)

type Manifest struct {
	DomainID string            `json:"domain_id"`
	Version  int               `json:"version"`
	Tool     string            `json:"tool"`
	Inputs   map[string]string `json:"inputs"`
	Outputs  map[string]string `json:"outputs"`
}

func Manifests() []Manifest {
	return []Manifest{
		{"coding", 1, "format-go", map[string]string{"source": "string"}, map[string]string{"formatted": "string"}},
		{"simulated-business", 1, "quote", map[string]string{"units": "integer", "unit_price_cents": "integer"}, map[string]string{"total_cents": "integer"}},
	}
}

func decode(input string, dst any) error {
	if len(input) > 64*1024 {
		return errors.New("tool input exceeds maximum size")
	}
	d := json.NewDecoder(strings.NewReader(input))
	d.DisallowUnknownFields()
	if err := d.Decode(dst); err != nil {
		return err
	}
	if err := d.Decode(new(any)); err != io.EOF {
		return errors.New("expected exactly one input")
	}
	return nil
}

// RunTool executes a named capability after the runner has verified the task grant.
func RunTool(domain, tool, input string) ([]byte, error) {
	switch {
	case domain == "coding" && tool == "format-go":
		var req struct {
			Source string `json:"source"`
		}
		if err := decode(input, &req); err != nil {
			return nil, err
		}
		formatted, err := format.Source([]byte(req.Source))
		if err != nil {
			return nil, err
		}
		if strings.TrimSpace(req.Source) == "" {
			return nil, errors.New("empty source")
		}
		return json.Marshal(map[string]string{"formatted": string(formatted)})
	case domain == "simulated-business" && tool == "quote":
		var req struct {
			Units     int64  `json:"units"`
			UnitPrice *int64 `json:"unit_price_cents"`
		}
		if err := decode(input, &req); err != nil {
			return nil, err
		}
		if req.Units < 1 || req.Units > 1000000 || req.UnitPrice == nil || *req.UnitPrice < 0 || *req.UnitPrice > 1000000000 {
			return nil, errors.New("invalid quote dimensions")
		}
		return json.Marshal(map[string]int64{"total_cents": req.Units * *req.UnitPrice})
	default:
		return nil, fmt.Errorf("unavailable capability %q for domain %q", tool, domain)
	}
}
