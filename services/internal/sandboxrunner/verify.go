package sandboxrunner

import (
	"encoding/json"
	"errors"
	"go/ast"
	"go/parser"
	"go/token"
	"reflect"
	"strconv"
	"strings"
)

func syntax(source string) (string, error) {
	set := token.NewFileSet()
	file, err := parser.ParseFile(set, "source.go", source, parser.ParseComments|parser.SkipObjectResolution)
	if err != nil {
		return "", err
	}
	var b strings.Builder
	err = ast.Fprint(&b, set, file, func(name string, v reflect.Value) bool {
		return v.Type() != reflect.TypeFor[token.Pos]() && name != "FileStart" && name != "FileEnd"
	})
	return b.String(), err
}
func verify(domain, tool, input, output string) error {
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
		original, err := syntax(req.Source)
		if err != nil {
			return invalid
		}
		actual, err := syntax(out["formatted"])
		if err != nil || original != actual {
			return invalid
		}
	default:
		return invalid
	}
	return nil
}
