//go:build linux

package broker

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"net/http/httptest"
	"os"
	osexec "os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

func TestWatchdogTerminatesBoundProcess(t *testing.T) {
	for _, reason := range []string{"STALLED", "CANCELLED", "DEADLINE", "REVOKED"} {
		t.Run(reason, func(t *testing.T) { watchdogTermination(t, reason) })
	}
}
func watchdogTermination(t *testing.T, wantReason string) {
	operation := "model.generate"
	if wantReason == "REVOKED" {
		operation = "monitored_model"
	}
	f := setupOperation(t, 0, operation)
	home := t.TempDir()
	bin := filepath.Join(home, "fake-codex")
	must(t, os.WriteFile(bin, []byte("#!/bin/sh\nif [ \"$1\" = login ]; then echo 'Logged in using ChatGPT'; exit 0; fi\necho $$ > \"$CODEX_HOME/pid\"\nexec sleep 50\n"), 0700))
	journal := t.TempDir()
	must(t, os.Chmod(journal, 0700))
	token := strings.Repeat("j", 40)
	gateway, err := providers.NewQuotaServer(token, map[string]string{"small": "fake-codex"}, providers.Codex{Binary: bin, Home: home}, journal, quota.Ledger{DB: f.db})
	must(t, err)
	defer func() { gateway.Close(); _ = gateway.Release() }()
	server := httptest.NewServer(gateway)
	defer server.Close()
	client, err := providers.NewClient(server.URL, token)
	must(t, err)
	f.handler.Gateway = client
	var approvalPath, tag string
	if wantReason == "REVOKED" {
		held := f.submit(t)
		if held.Code != 202 {
			t.Fatal(held.Code, held.Body.String())
		}
		var out Result
		must(t, json.Unmarshal(held.Body.Bytes(), &out))
		approvalPath, tag = f.approve(t, out.Action)
	}
	done := make(chan int, 1)
	go func() { done <- f.submit(t).Code }()
	deadline := time.Now().Add(10 * time.Second)
	var pid int
	var external sql.NullString
	for time.Now().Before(deadline) {
		b, _ := os.ReadFile(filepath.Join(home, "pid"))
		pid, _ = strconv.Atoi(strings.TrimSpace(string(b)))
		_ = f.db.QueryRow("SELECT external_ref FROM public.broker_dispatch WHERE run_id=$1", f.action.RunID).Scan(&external)
		if pid > 0 && external.Valid {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if pid <= 0 || !external.Valid {
		t.Fatal("fake process not registered")
	}
	signal := wire(t, map[string]any{"run_id": f.action.RunID, "task_id": f.action.TaskID, "idempotency_key": f.action.IdempotencyKey})
	if resp := request(f.handler, "POST", "/internal/v1/heartbeat", f.assertion, signal, nil); resp.Code != 204 {
		t.Fatal(resp.Code)
	}
	wrong := wire(t, map[string]any{"run_id": f.action.RunID, "task_id": f.action.TaskID, "idempotency_key": "different"})
	if resp := request(f.handler, "POST", "/internal/v1/cancel-task", f.assertion, wrong, nil); resp.Code != 404 {
		t.Fatal(resp.Code)
	}
	watchdog := Watchdog{DB: f.db, Jobs: client, Stall: 5 * time.Second}
	must(t, watchdog.Step(context.Background()))
	if err = syscall.Kill(pid, 0); err != nil {
		t.Fatal("healthy process stopped")
	}
	switch wantReason {
	case "REVOKED":
		resp := request(f.api, "POST", approvalPath, f.owner, []byte(`{"decision":"REVOKED"}`), map[string]string{"If-Match": tag})
		if resp.Code != 200 {
			t.Fatal(resp.Code, resp.Body.String())
		}
	case "CANCELLED":
		if resp := request(f.handler, "POST", "/internal/v1/cancel-task", f.assertion, signal, nil); resp.Code != 204 {
			t.Fatal(resp.Code)
		}
	case "DEADLINE":
		exec(t, f.db, "UPDATE public.broker_dispatch SET created_at=clock_timestamp()-interval '76 seconds' WHERE run_id=$1", f.action.RunID)
	default:
		exec(t, f.db, "UPDATE public.worker_heartbeats SET seen_at=clock_timestamp()-interval '40 seconds' WHERE action_id IN(SELECT action_id FROM public.broker_dispatch WHERE run_id=$1)", f.action.RunID)
	}
	if wantReason == "STALLED" {
		binary := filepath.Join(t.TempDir(), "broker")
		build := osexec.Command("go", "build", "-buildvcs=false", "-o", binary, "../../cmd/broker")
		if b, e := build.CombinedOutput(); e != nil {
			t.Fatal(e, string(b))
		}
		secret := filepath.Join(t.TempDir(), "token")
		must(t, os.WriteFile(secret, []byte(token), 0600))
		process := osexec.Command(binary, "watchdog")
		process.Env = append(os.Environ(), "GATEWAY_URL="+server.URL, "NUSA_GATEWAY_TOKEN_FILE="+secret)
		must(t, process.Start())
		defer func() { _ = process.Process.Signal(syscall.SIGTERM); _ = process.Wait() }()
	} else {
		must(t, watchdog.Step(context.Background()))
	}
	select {
	case status := <-done:
		if status < 400 {
			t.Fatal("stalled job accepted")
		}
	case <-time.After(8 * time.Second):
		t.Fatal("watchdog failed to stop child")
	}
	if err = syscall.Kill(pid, 0); !errors.Is(err, syscall.ESRCH) {
		t.Fatalf("child still present: %v", err)
	}
	// A different supervisor object resumes the persisted incident.
	exec(t, f.db, "UPDATE public.watchdog_incidents SET next_check=clock_timestamp() WHERE action_id IN(SELECT action_id FROM public.broker_dispatch WHERE run_id=$1)", f.action.RunID)
	restarted := Watchdog{DB: f.db, Jobs: client, Stall: 5 * time.Second}
	must(t, restarted.Step(context.Background()))
	var state, reason string
	must(t, f.db.QueryRow("SELECT w.state,w.reason FROM public.watchdog_incidents w JOIN public.broker_dispatch d USING(action_id) WHERE d.run_id=$1", f.action.RunID).Scan(&state, &reason))
	if state != "CANCELLED" || reason != wantReason {
		t.Fatal(state, reason)
	}
	if replay := f.submit(t); replay.Code != 409 {
		t.Fatal("uncertain action replayed", replay.Code)
	}
	f.expectCounts(t, 0, 0)
}
