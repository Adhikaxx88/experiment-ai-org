//go:build linux

package providers

import (
	"context"
	"strings"
	"testing"
)

const validSchema = `{"type":"object","properties":{"score":{"type":"integer"}},"required":["score"],"additionalProperties":false}`

func TestStructuredOutput(t *testing.T) {
	for _, tc := range []struct{ name, out, status, code string }{{"valid", `{"score":1}`, "completed", ""}, {"invalid_json", "not json", "failed", "invalid_structured_output"}, {"wrong_type", `{"score":"1"}`, "failed", "invalid_structured_output"}, {"extra_key", `{"score":1,"extra":true}`, "failed", "invalid_structured_output"}, {"huge_exponent", `{"score":1e999999999}`, "failed", "invalid_structured_output"}} {
		t.Run(tc.name, func(t *testing.T) {
			s := setup(t, adapterFunc(func(context.Context, string, Request) (Result, *Problem) { return Result{OutputText: tc.out}, nil }))
			body := strings.TrimSuffix(input, "}") + `,"schema":` + validSchema + `}`
			id := jobID(t, check(t, s, "POST", "/v1/jobs", body, token, 202, "running"))
			j := waitJob(t, s, id, tc.status)
			if tc.code != "" {
				if j.Output != nil || j.Error == nil || j.Error.Code != tc.code {
					t.Fatal("accepted invalid evaluator result")
				}
			} else if j.Output == nil || string(j.Output.OutputJSON) != tc.out {
				t.Fatal("missing validated output")
			}
		})
	}
}
