package knowledge

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type fakeTransport func(*http.Request) (*http.Response, error)

func (f fakeTransport) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func TestEmbeddingTransport(t *testing.T) {
	cfg := `{"project":"b8335bf7-8f60-4a78-bba2-5a14be1906e7","tenant":"b8335bf7-8f60-4a78-bba2-5a14be1906e8","resource":"manual","secret_file":"/run/secrets/kb_openrouter"}`
	p, err := NewOpenRouter(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if p.matches(p.Tenant, p.Tenant, p.Resource) || p.matches(p.Project, p.Project, p.Resource) || p.matches(p.Tenant, p.Project, "private") {
		t.Fatal("scope escaped")
	}
	p.SecretFile = filepath.Join(t.TempDir(), "synthetic")
	if err = os.WriteFile(p.SecretFile, []byte("fake-local-fixture"), 0600); err != nil {
		t.Fatal(err)
	}
	vector := make([]float64, Width)
	vector[0] = 1
	response := func(model string, values []float64) string {
		b, _ := json.Marshal(map[string]any{"model": model, "data": []any{map[string]any{"index": 0, "embedding": values}}})
		return string(b)
	}
	good := response(embeddingModel, vector)
	for _, test := range []struct {
		status int
		body   string
		ok     bool
	}{{200, good, true}, {200, response("another", vector), false}, {200, response(embeddingModel, vector[:3]), false}, {200, response(embeddingModel, make([]float64, Width)), false}, {429, "", false}, {302, "", false}} {
		calls := 0
		p.client.Transport = fakeTransport(func(r *http.Request) (*http.Response, error) {
			calls++
			if r.URL.String() != embeddingEndpoint || r.Method != "POST" || r.Header.Get("Authorization") != "Bearer fake-local-fixture" {
				t.Fatal("invalid request")
			}
			var b struct {
				Model      string
				Dimensions int
				Input      string
				Provider   struct {
					Only           []string
					AllowFallbacks *bool `json:"allow_fallbacks"`
					ZDR            bool
				}
			}
			if json.NewDecoder(r.Body).Decode(&b) != nil || b.Model != embeddingModel || b.Dimensions != Width || b.Input != "dua kursi hitam" || len(b.Provider.Only) != 1 || b.Provider.Only[0] != "OpenAI" || b.Provider.AllowFallbacks == nil || *b.Provider.AllowFallbacks || !b.Provider.ZDR {
				t.Fatal("invalid routing policy")
			}
			return &http.Response{StatusCode: test.status, Body: io.NopCloser(strings.NewReader(test.body)), Header: make(http.Header)}, nil
		})
		_, err := p.embed(context.Background(), "dua kursi hitam")
		if (err == nil) != test.ok || calls != 1 {
			t.Fatal("unexpected verdict or retry")
		}
	}
}
