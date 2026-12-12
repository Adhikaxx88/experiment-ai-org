package health

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"strings"
	"testing"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/telemetry"
)

// Use the disposable evidence harness. The worker, broker and gateway all
// handle real local HTTP requests without any credentials or external calls.
func TestWorkerBrokerGateway(t *testing.T) {
	if os.Getenv("NUSA_T03_TEST") != "write" {
		t.Skip("use bash scripts/check_t02.sh evidence")
	}
	seen := make(chan string, 1)
	gateway := httptest.NewServer(telemetry.HTTP(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seen <- r.Header.Get("traceparent")
		w.Write([]byte(`{"status":"ok"}`))
	})))
	defer gateway.Close()
	broker := httptest.NewServer(handler(func(ctx context.Context) bool { return Probe(ctx, gateway.URL) }))
	defer broker.Close()
	cmd := exec.CommandContext(t.Context(), "python", "-B", "-c", `
import sys
from contextlib import redirect_stderr
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
from worker.service import HealthHandler

with redirect_stderr(sys.stdout), ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler) as server:
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = HTTPConnection(*server.server_address, timeout=5)
    client.request("GET", "/ready", headers={"traceparent":"00-"+"a"*32+"-"+"b"*16+"-01"})
    response = client.getresponse()
    assert response.status == 200
    response.read()
    client.close()
    server.shutdown()
`)
	cmd.Dir = "../../.."
	cmd.Env = []string{"BROKER_ADDRESS=" + strings.TrimPrefix(broker.URL, "http://")}
	var buf bytes.Buffer
	cmd.Stdout = &buf
	cmd.Stderr = os.Stderr
	if err := cmd.Run(); err != nil {
		t.Fatalf("worker: %v %s", err, buf.String())
	}
	var log struct {
		Span  string `json:"span_id"`
		Trace string `json:"trace_id"`
	}
	if err := json.Unmarshal(buf.Bytes(), &log); err != nil {
		t.Fatalf("unexpected worker response %q: %v", buf.String(), err)
	}
	select {
	case parent := <-seen:
		if log.Trace != strings.Repeat("a", 32) || !strings.HasPrefix(parent, "00-"+log.Trace+"-") || strings.Contains(parent, log.Span) {
			t.Fatal("trace or parent lost")
		}
	default:
		t.Fatal("gateway was not reached")
	}
}
