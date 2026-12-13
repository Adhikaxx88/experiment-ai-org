package broker

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	osexec "os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
)

func TestFinalProcurement(t *testing.T) {
	ctx := context.Background()
	var owner http.Handler
	var token, origin string
	const key = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
	browser := os.Getenv("NUSA_T24_UI_DIST") != ""
	ui := func(phase string, run c.UUID) string {
		cmd := osexec.Command("python3", "../../../tests/e2e/procurement_ui.py", phase, origin, string(run))
		cmd.Env = append(os.Environ(), "NUSA_T24_TEST_GRANT="+key)
		cmd.Stderr = os.Stderr
		out, err := cmd.Output()
		must(t, err)
		return strings.TrimSpace(string(out))
	}
	f := setupCase(t, 80000, "order.create", func(db *sql.DB, s *Service, cs c.Case) c.UUID {
		digest := sha256.Sum256([]byte(key))
		t.Setenv("NUSA_API_GRANTS", string(wire(t, []map[string]any{{"project": cs.Scope.Project, "actor": "owner", "role": "owner", "sha256": hex.EncodeToString(digest[:])}})))
		var err error
		owner, err = api.New(db, s.Evidence, func(context.Context) bool { return true })
		must(t, err)
		login := request(owner, "POST", "/api/v1/session", key, nil, nil)
		var session struct{ Token string }
		must(t, json.Unmarshal(login.Body.Bytes(), &session))
		if login.Code != 201 || session.Token == "" {
			t.Fatal("owner login failed")
		}
		token = session.Token
		if browser {
			mux := http.NewServeMux()
			mux.Handle("/api/", owner)
			mux.Handle("/", http.FileServer(http.Dir(os.Getenv("NUSA_T24_UI_DIST"))))
			server := httptest.NewServer(mux)
			t.Cleanup(server.Close)
			origin = server.URL
			return c.UUID(ui("submit", ""))
		}
		cs.Goal = "Purchase 20 black chairs for USD 800 total"
		r := request(owner, "POST", "/api/v1/runs", token, wire(t, cs), map[string]string{"Idempotency-Key": "t24-order"})
		if r.Code != 202 {
			t.Fatal(r.Code, r.Body.String())
		}
		var submitted struct {
			Run c.UUID `json:"run_id"`
		}
		must(t, json.Unmarshal(r.Body.Bytes(), &submitted))
		return submitted.Run
	})
	planner := os.Getenv("NUSA_T24_PLANNER_PYTHON")
	checkpoint := filepath.Join(t.TempDir(), "scheduler.db")
	protected := httptest.NewServer(f.handler)
	defer protected.Close()
	verifiedCase, err := (store.Store{DB: f.db}).Case(ctx, f.project, f.action.RunID)
	must(t, err)
	if string(verifiedCase.Goal) != "Purchase 20 black chairs for USD 800 total" {
		t.Fatal("incorrect submitted goal")
	}
	wave := func(phase string) {
		if planner == "" {
			return
		}
		f.action.IdempotencyKey = c.Key(f.action.TaskID)
		input := map[string]any{"phase": phase, "checkpoint": checkpoint, "address": strings.TrimPrefix(protected.URL, "http://"), "goal": verifiedCase.Goal, "criteria": verifiedCase.SuccessCriteria, "action": f.action, "headers": map[string]string{"Authorization": "Bearer " + f.assertion, "Nusa-Grant": string(f.grant), "Nusa-Agent-Version": "1", "Nusa-Tool-Version": "1", "Nusa-Resource-Version": "1", "Nusa-Model-Version": "1"}}
		cmd := osexec.Command(planner, "-B", "-m", "tests.e2e.procurement_wave")
		cmd.Dir = "../../.."
		cmd.Stdin = strings.NewReader(string(wire(t, input)))
		cmd.Stderr = os.Stderr
		must(t, cmd.Run())
	}
	wave("plan")
	held := f.submit(t)
	if held.Code != 202 {
		t.Fatal(held.Code, held.Body.String())
	}
	var pending Result
	must(t, json.Unmarshal(held.Body.Bytes(), &pending))
	if pending.State != "WAITING_APPROVAL" {
		t.Fatal(pending.State)
	}
	f.expectCounts(t, 0, 0)
	f.approve(t, pending.Action)
	wave("resume")
	result := f.submit(t)
	if result.Code != 200 || f.submit(t).Code != 200 {
		t.Fatal("approved dispatch or replay failed", result.Body.String())
	}
	f.expectCounts(t, 1, 1)
	var item, color string
	var quantity, cents int
	must(t, f.db.QueryRow("SELECT item,color,quantity,amount_cents FROM public.broker_simulated_orders WHERE action_id=$1", pending.Action).Scan(&item, &color, &quantity, &cents))
	if item != "chair" || color != "black" || quantity != 20 || cents != 80000 {
		t.Fatal("order mismatch")
	}
	audit, err := f.handler.Evidence.Snapshot(ctx, evidence.Principal{Project: f.project, Actor: "owner"}, f.action.RunID)
	must(t, err)
	if !audit.Verified {
		t.Fatal("unverified persisted audit")
	}
	count := 0
	for _, event := range audit.Events {
		if event.Kind != "outcome.recorded" {
			continue
		}
		count++
		r := request(owner, "GET", "/api/v1/runs/"+string(f.action.RunID)+"/artifacts/"+string(event.Artifact), token, nil, nil)
		if r.Code != 200 {
			t.Fatal(r.Code, r.Body.String())
		}
		var actual evidence.ReadBack
		must(t, json.Unmarshal(r.Body.Bytes(), &actual))
		if actual.Status != "VERIFIED" || actual.Quantity != 20 || actual.AmountCents != 80000 {
			t.Fatal("incorrect artifact")
		}
		if folder := os.Getenv("NUSA_T24_BACKUP_INPUT"); folder != "" {
			raw, e := os.ReadFile(filepath.Join(os.Getenv("NUSA_ARTIFACT_DIR"), string(event.Artifact)))
			must(t, e)
			must(t, os.WriteFile(filepath.Join(folder, string(event.Artifact)), raw, 0600))
			must(t, os.WriteFile(filepath.Join(folder, "run-id"), []byte(f.action.RunID), 0600))
		}
	}
	if count != 1 {
		t.Fatal("unexpected outcome count", count)
	}
	if browser {
		ui("verify", f.action.RunID)
	}
}
