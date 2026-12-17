package broker

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"testing"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

func TestWorkerReceiptStatus(t *testing.T) {
	f := setup(t, 10000)
	var otherProject, wrongTask c.UUID
	must(t, f.db.QueryRow("SELECT gen_random_uuid(),gen_random_uuid()").Scan(&otherProject, &wrongTask))
	keyA, keyB, keyC, keyD := strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("c", 64), strings.Repeat("d", 64)
	grants := []map[string]any{}
	add := func(key, actor, role string, project c.UUID) {
		digest := sha256.Sum256([]byte(key))
		grants = append(grants, map[string]any{"project": project, "actor": actor, "role": role, "sha256": hex.EncodeToString(digest[:])})
	}
	add(keyA, "scheduler", "worker", f.project)
	add(keyB, "other-scheduler", "worker", f.project)
	add(keyC, "scheduler", "worker", otherProject)
	add(keyD, "owner", "owner", f.project)
	t.Setenv("NUSA_API_GRANTS", string(wire(t, grants)))
	server, err := api.New(f.db, f.handler.Evidence, func(context.Context) bool { return true })
	must(t, err)
	login := func(key string) string {
		r := request(server, "POST", "/api/v1/session", key, nil, nil)
		if r.Code != http.StatusCreated {
			t.Fatalf("login status %d", r.Code)
		}
		var session struct{ Token string }
		must(t, json.Unmarshal(r.Body.Bytes(), &session))
		return session.Token
	}
	worker, other, cross, owner := login(keyA), login(keyB), login(keyC), login(keyD)
	exec(t, f.db, `INSERT INTO public.run_leases(project_id,run_id,holder,generation,expires_at)
 VALUES($1,$2,'scheduler',2,clock_timestamp()+interval '10 minutes')`, f.project, f.action.RunID)
	path := fmt.Sprintf("/api/v1/runs/%s/tasks/%s/receipt-status", f.action.RunID, f.action.TaskID)
	get := func(url, token, generation string, want int) map[string]string {
		t.Helper()
		r := request(server, "GET", url, token, nil, map[string]string{"Lease-Generation": generation})
		if r.Code != want {
			t.Fatalf("status %d want %d: %s", r.Code, want, r.Body.String())
		}
		if want != http.StatusOK {
			if strings.Contains(r.Body.String(), "receipt_id") {
				t.Fatal("receipt disclosed on error")
			}
			return nil
		}
		if r.Header().Get("Cache-Control") != "no-store" {
			t.Fatal("status may be cached")
		}
		var result map[string]string
		must(t, json.Unmarshal(r.Body.Bytes(), &result))
		if result["run_id"] != string(f.action.RunID) || result["task_id"] != string(f.action.TaskID) {
			t.Fatal("wrong echoed scope")
		}
		return result
	}
	get(path, worker, "01", http.StatusBadRequest)
	get(path, worker, "1", http.StatusForbidden)
	get(path, other, "2", http.StatusForbidden)
	get(path, cross, "2", http.StatusForbidden)
	get(path, owner, "2", http.StatusForbidden)
	get(path, keyA, "2", http.StatusUnauthorized)
	get(strings.Replace(path, string(f.action.TaskID), string(wrongTask), 1), worker, "2", http.StatusForbidden)
	f.expectCounts(t, 0, 0)
	before := get(path, worker, "2", http.StatusOK)
	if before["state"] != "NEEDS_REVIEW" || len(before) != 3 {
		t.Fatalf("unexpected empty view: %v", before)
	}
	f.action.IdempotencyKey = c.Key(f.action.TaskID)
	r := f.submit(t)
	if r.Code != http.StatusOK {
		t.Fatalf("fixture dispatch status %d: %s", r.Code, r.Body.String())
	}
	var result Result
	must(t, json.Unmarshal(r.Body.Bytes(), &result))
	for range 2 {
		got := get(path, worker, "2", http.StatusOK)
		if got["state"] != "COMPLETED" || got["action_id"] != string(result.Action) || got["receipt_id"] != string(result.Receipt) || len(got) != 5 {
			t.Fatalf("wrong receipt view: %v", got)
		}
	}
	exec(t, f.db, "UPDATE public.run_leases SET holder='other-scheduler',generation=3 WHERE run_id=$1", f.action.RunID)
	get(path, worker, "2", http.StatusForbidden)
	if takeover := get(path, other, "3", http.StatusOK); takeover["receipt_id"] != string(result.Receipt) {
		t.Fatal("new lease holder could not recover proven receipt")
	}
	exec(t, f.db, "INSERT INTO public.watchdog_incidents(action_id,reason) VALUES($1,'STALLED')", result.Action)
	got := get(path, other, "3", http.StatusOK)
	if got["state"] != "NEEDS_REVIEW" || got["receipt_id"] != "" {
		t.Fatal("leaked receipt before operator reconciliation")
	}
	var incident string
	must(t, f.db.QueryRow("SELECT state FROM public.watchdog_incidents WHERE action_id=$1", result.Action).Scan(&incident))
	if incident == "RECONCILED" {
		t.Fatal("read reconciled the incident")
	}
	exec(t, f.db, "UPDATE public.watchdog_incidents SET state='RECONCILED' WHERE action_id=$1", result.Action)
	exec(t, f.db, "UPDATE public.broker_dispatch SET receipt_id=gen_random_uuid() WHERE action_id=$1", result.Action)
	got = get(path, other, "3", http.StatusOK)
	if got["state"] != "NEEDS_REVIEW" || got["receipt_id"] != "" {
		t.Fatal("returned mismatched receipt")
	}
	exec(t, f.db, "UPDATE public.run_leases SET expires_at=clock_timestamp()-interval '1 second' WHERE run_id=$1", f.action.RunID)
	get(path, other, "3", http.StatusForbidden)
	f.expectCounts(t, 1, 1)
}
