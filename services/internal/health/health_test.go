package health

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestReadinessIsIndependentOfLiveness(t *testing.T) {
	h := handler(func(ctx context.Context) bool {
		if _, ok := ctx.Deadline(); !ok {
			t.Error("missing deadline")
		}
		return false
	})
	for _, tc := range []struct {
		method, path string
		code         int
	}{
		{"GET", "/health", 200},
		{"GET", "/ready", 503},
		{"POST", "/ready", 405},
		{"POST", "/runs", 404},
		{"GET", "/ready/extra", 404},
	} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest(tc.method, tc.path, nil))
		if w.Code != tc.code {
			t.Errorf("%s %s: got %d, want %d", tc.method, tc.path, w.Code, tc.code)
		}
	}
}

func TestProbe(t *testing.T) {
	s := httptest.NewServer(handler(nil))
	defer s.Close()
	if !Probe(t.Context(), s.URL) {
		t.Fatal("standalone service should be ready")
	}
	for _, tc := range []struct {
		code int
		body string
	}{
		{503, `{"status":"ok"}`}, {200, `{"status":"pending"}`}, {200, "invalid"}, {302, ""},
		{200, `{"status":"ok"}junk`},
	} {
		bad := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Location", s.URL+"/ready")
			w.WriteHeader(tc.code)
			w.Write([]byte(tc.body))
		}))
		if Probe(t.Context(), bad.URL) {
			t.Errorf("accepted %d %q", tc.code, tc.body)
		}
		bad.Close()
	}
}
