package telemetry

import (
	"bytes"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestPropagationAndRedaction(t *testing.T) {
	var buf bytes.Buffer
	old := local
	local = slog.New(slog.NewJSONHandler(&buf, nil))
	defer func() { local = old }()
	trace := strings.Repeat("b", 32)
	parent := "00-" + trace + "-" + strings.Repeat("a", 16) + "-01"
	h := HTTP(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if ID(r.Context()) != trace || Header(r.Context()) == parent {
			t.Error("missing child span")
		}
		w.WriteHeader(503)
	}))
	req := httptest.NewRequest("GET", "/secret?token=do-not-print", nil)
	req.Header.Set("Authorization", "Bearer do-not-print")
	req.Header.Set("traceparent", parent)
	out := httptest.NewRecorder()
	h.ServeHTTP(out, req)
	var record map[string]any
	if json.Unmarshal(buf.Bytes(), &record) != nil || strings.Contains(buf.String(), "do-not-print") ||
		record["status"] != float64(503) || record["trace_id"] != trace || record["parent_span_id"] != strings.Repeat("a", 16) ||
		out.Header().Get("traceparent") != "00-"+trace+"-"+record["span_id"].(string)+"-01" {
		t.Fatal("unsafe or invalid log")
	}
	for _, raw := range []string{"", "token", strings.Replace(parent, trace, strings.Repeat("0", 32), 1), strings.Replace(parent, strings.Repeat("a", 16), strings.Repeat("0", 16), 1)} {
		ctx := FromParent(t.Context(), raw)
		if ID(ctx) == trace || !parentFormat.MatchString(Header(ctx)) || strings.Trim(ID(ctx), "0") == "" {
			t.Fatal("invalid parent accepted")
		}
	}
}
