//go:build linux

package providers

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const token = "synthetic-gateway-test-token-0123456789"
const input = `{"request_id":"r1","run_id":"run1","provider":"codex","model":"test","prompt":"hello"}`

func call(s http.Handler, method, path, body, auth string) (int, []byte) {
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.Header.Set("Content-Type", "application/json")
	if auth != "" {
		r.Header.Set("Authorization", "Bearer "+auth)
	}
	w := httptest.NewRecorder()
	s.ServeHTTP(w, r)
	return w.Code, w.Body.Bytes()
}
func check(t *testing.T, s http.Handler, method, path, body, auth string, status int, contains string) []byte {
	t.Helper()
	code, b := call(s, method, path, body, auth)
	if code != status || !bytes.Contains(b, []byte(contains)) {
		t.Fatalf("%s %s got %d %s; want %d %s", method, path, code, b, status, contains)
	}
	return b
}
func jobID(t *testing.T, b []byte) string {
	t.Helper()
	var j Job
	if err := json.Unmarshal(b, &j); err != nil || j.ID == "" {
		t.Fatalf("bad job %s", b)
	}
	return j.ID
}
func waitJob(t *testing.T, s *Server, id, want string) Job {
	t.Helper()
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		_, b := call(s, "GET", "/v1/jobs/"+id, "", token)
		var j Job
		_ = json.Unmarshal(b, &j)
		if j.Status == want {
			return j
		}
		if j.Status != "running" && j.Status != "cancelling" {
			t.Fatalf("unexpected terminal %s: %s", j.Status, b)
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatal("job did not finish")
	return Job{}
}

type adapterFunc func(context.Context, string, Request) (Result, *Problem)

func (f adapterFunc) Execute(c context.Context, m string, r Request) (Result, *Problem) {
	return f(c, m, r)
}
func setup(t *testing.T, a Adapter) *Server {
	t.Helper()
	s, e := NewServer(token, map[string]string{"test": "test-model"}, a)
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(s.Close)
	return s
}
func TestHTTPValidationAndRegistry(t *testing.T) {
	s := setup(t, adapterFunc(func(context.Context, string, Request) (Result, *Problem) { return Result{OutputText: "ok"}, nil }))
	for _, p := range []string{"/health", "/ready"} {
		check(t, s, "GET", p, "", "", 200, "ok")
	}
	check(t, s, "GET", "/v1/providers", "", "", 401, "unauthorized")
	check(t, s, "GET", "/v1/models", "", token, 200, "test-model")
	check(t, s, "GET", "/v1/providers", "", token, 200, "codex")
	for _, b := range []string{`{`, input + `{}`, strings.Replace(input, `"prompt":"hello"`, `"prompt":"x","prompt":"hello"`, 1), strings.Replace(input, `"provider":"codex"`, `"provider":"other"`, 1), strings.Replace(input, `"model":"test"`, `"model":"unknown"`, 1), strings.TrimSuffix(input, "}") + `,"unknown":true}`, strings.TrimSuffix(input, "}") + `,"schema":{"type":"object"}}`} {
		check(t, s, "POST", "/v1/jobs", b, token, 400, "")
	}
	check(t, s, "GET", "/v1/jobs/missing", "", token, 404, "not_found")
	check(t, s, "POST", "/v1/chat/completions", input, token, 404, "not_found")
}
func TestReplayBusyAndCancel(t *testing.T) {
	var calls atomic.Int32
	release := make(chan struct{})
	s := setup(t, adapterFunc(func(ctx context.Context, _ string, _ Request) (Result, *Problem) {
		calls.Add(1)
		<-ctx.Done()
		<-release
		return Result{}, nil
	}))
	id := jobID(t, check(t, s, "POST", "/v1/jobs", input, token, 202, "running"))
	b := check(t, s, "POST", "/v1/jobs", input, token, 200, id)
	if jobID(t, b) != id {
		t.Fatal("replayed different id")
	}
	check(t, s, "POST", "/v1/jobs", strings.Replace(input, "hello", "other", 1), token, 409, "idempotency_conflict")
	other := strings.Replace(input, "r1", "r2", 1)
	check(t, s, "POST", "/v1/jobs", other, token, 429, "gateway_busy")
	check(t, s, "POST", "/v1/jobs/"+id+"/cancel", "", token, 200, "cancelling")
	check(t, s, "POST", "/v1/jobs", other, token, 429, "gateway_busy")
	close(release)
	waitJob(t, s, id, "cancelled")
	if calls.Load() != 1 {
		t.Fatal("multiple calls")
	}
	check(t, s, "POST", "/v1/jobs", input, token, 200, "cancelled")
}
func TestDisabled(t *testing.T) {
	s, e := NewServer("", nil, nil)
	if e != nil {
		t.Fatal(e)
	}
	check(t, s, "GET", "/ready", "", "", 200, "ok")
	check(t, s, "POST", "/v1/jobs", input, token, 503, "gateway_not_configured")
}

const successful = `{"type":"thread.started","thread_id":"fake"}
{"type":"turn.started"}
{"type":"item.completed","item":{"type":"agent_message","text":"hello"}}
{"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":5}}`

func fake(t *testing.T, login, run string) Codex {
	t.Helper()
	root := t.TempDir()
	path := filepath.Join(root, "codex")
	script := "#!/bin/sh\nset -eu\nif [ \"$1\" = login ]; then\n" + login + "\nexit 0\nfi\n[ -z \"${OPENAI_API_KEY:-}\" ]\n[ -z \"${NUSA_CODEX_TOKEN_FILE:-}\" ]\n[ \"$HOME\" = \"$PWD\" ]\n[ \"$HOME\" != \"$CODEX_HOME\" ]\ncase \" $* \" in *\" --ephemeral \"*) ;; *) exit 7;; esac\ncase \" $* \" in *\" --sandbox read-only \"*) ;; *) exit 7;; esac\ncase \" $* \" in *\" --json \"*) ;; *) exit 7;; esac\n" + run + "\n"
	if e := os.WriteFile(path, []byte(script), 0700); e != nil {
		t.Fatal(e)
	}
	return Codex{Binary: path, Home: root}
}
func TestFakeCLI(t *testing.T) {
	t.Setenv("OPENAI_API_KEY", "DO-NOT-PASS-TO-CLI")
	t.Setenv("NUSA_CODEX_TOKEN_FILE", "DO-NOT-PASS-TO-CLI")
	for _, tc := range []struct{ name, login, run, status, code string }{
		{"success", "echo 'Logged in using ChatGPT'", "cat >/dev/null\nprintf '%s\\n' '" + successful + "'", "completed", ""},
		{"expired", "echo 'Not Logged in using ChatGPT'", "exit 99", "failed", "codex_chatgpt_login_required"},
		{"malformed", "echo 'Logged in using ChatGPT'", "echo '{invalid'", "failed", "invalid_codex_output"},
		{"rate_limit", "echo 'Logged in using ChatGPT'", `echo '{"type":"error","message":"429 Too Many Requests"}'; exit 1`, "failed", "provider_rate_limited"},
		{"unexpected_tool", "echo 'Logged in using ChatGPT'", `echo '{"type":"turn.started"}'; echo '{"type":"item.started","item":{"type":"command_execution"}}'`, "failed", "unexpected_cli_item"},
		{"timeout", "echo 'Logged in using ChatGPT'", "sleep 30", "timed_out", "codex_timeout"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			s := setup(t, fake(t, tc.login, tc.run))
			body := input
			if tc.name == "timeout" {
				body = strings.TrimSuffix(body, "}") + `,"timeout_seconds":1}`
			}
			id := jobID(t, check(t, s, "POST", "/v1/jobs", body, token, 202, "running"))
			j := waitJob(t, s, id, tc.status)
			if tc.code != "" {
				if j.Error == nil || j.Error.Code != tc.code || j.Output != nil {
					t.Fatalf("bad failure %#v", j)
				}
			} else if j.Output == nil || j.Output.OutputText != "hello" {
				t.Fatal("bad output")
			}
		})
	}
}
func TestFakeCancellationAndCleanup(t *testing.T) {
	a := fake(t, "echo 'Logged in using ChatGPT'", `sleep 30 &
printf '%s' "$!" > "$CODEX_HOME/childpid"
wait`)
	s := setup(t, a)
	id := jobID(t, check(t, s, "POST", "/v1/jobs", input, token, 202, "running"))
	f := filepath.Join(a.Home, "childpid")
	var pid []byte
	for start := time.Now(); time.Since(start) < 2*time.Second; {
		pid, _ = os.ReadFile(f)
		if len(pid) > 0 {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if len(pid) == 0 {
		t.Fatal("child did not start")
	}
	check(t, s, "POST", "/v1/jobs/"+id+"/cancel", "", token, 200, "cancelling")
	waitJob(t, s, id, "cancelled")
	status, e := os.ReadFile(fmt.Sprintf("/proc/%s/stat", pid))
	if e == nil && !bytes.Contains(status, []byte(") Z ")) {
		t.Fatalf("child still executing: %s", status)
	}
}
func TestBoundedOutput(t *testing.T) {
	a := fake(t, "echo 'Logged in using ChatGPT'", "head -c 1100000 /dev/zero")
	s := setup(t, a)
	id := jobID(t, check(t, s, "POST", "/v1/jobs", input, token, 202, "running"))
	j := waitJob(t, s, id, "failed")
	if j.Output != nil {
		t.Fatal("invalid oversized output accepted")
	}
}

func TestFreshSessionLoopback(t *testing.T) {
	a := fake(t, "echo 'Logged in using ChatGPT'", `printf '%s\n' "$PWD" >> "$CODEX_HOME/dirs"
cat >/dev/null
printf '%s\n' '`+successful+`'`)
	s := setup(t, a)
	h := httptest.NewServer(s)
	defer h.Close()
	for i := 0; i < 2; i++ {
		body := strings.Replace(input, "r1", fmt.Sprintf("r%d", i), 1)
		r, e := http.NewRequest(http.MethodPost, h.URL+"/v1/jobs", strings.NewReader(body))
		if e != nil {
			t.Fatal(e)
		}
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("Authorization", "Bearer "+token)
		resp, e := h.Client().Do(r)
		if e != nil {
			t.Fatal(e)
		}
		var j Job
		e = json.NewDecoder(resp.Body).Decode(&j)
		resp.Body.Close()
		if e != nil || resp.StatusCode != 202 {
			t.Fatalf("bad create: %v %d", e, resp.StatusCode)
		}
		waitJob(t, s, j.ID, "completed")
	}
	b, e := os.ReadFile(filepath.Join(a.Home, "dirs"))
	if e != nil {
		t.Fatal(e)
	}
	dirs := strings.Fields(string(b))
	if len(dirs) != 2 || dirs[0] == dirs[1] {
		t.Fatalf("not isolated: %v", dirs)
	}
	for _, d := range dirs {
		if _, e := os.Stat(d); !os.IsNotExist(e) {
			t.Fatal("workspace not removed")
		}
	}
}
