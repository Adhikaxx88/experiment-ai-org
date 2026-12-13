package sandboxrunner

import (
	"encoding/json"
	"errors"
	"go/format"
	"strconv"
)

// Verify checks an artifact against the original domain input.
func Verify(domain, tool, input, output string) error {
	invalid := errors.New("sandbox domain verification failed")
	switch {
	case domain == "simulated-business" && tool == "quote":
		var req struct {
			Units int64 `json:"units"`
			Price int64 `json:"unit_price_cents"`
		}
		var out map[string]json.RawMessage
		if json.Unmarshal([]byte(input), &req) != nil || json.Unmarshal([]byte(output), &out) != nil || len(out) != 1 || req.Units < 1 || req.Units > 1000000 || req.Price < 0 || req.Price > 1000000000 {
			return invalid
		}
		if string(out["total_cents"]) != strconv.FormatInt(req.Units*req.Price, 10) {
			return invalid
		}
	case domain == "coding" && tool == "format-go":
		var req struct {
			Source string `json:"source"`
		}
		var out map[string]string
		if json.Unmarshal([]byte(input), &req) != nil || json.Unmarshal([]byte(output), &out) != nil || len(out) != 1 {
			return invalid
		}
		original, err := format.Source([]byte(req.Source))
		if err != nil {
			return invalid
		}
		if string(original) != out["formatted"] {
			return invalid
		}
	default:
		return invalid
	}
	return nil
}
