package broker

import (
	"bufio"
	"context"
	"database/sql"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	osexec "os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
)

// Only the existing disposable fixture (nonce checked before this helper)
// may provide a second empty DB on the same loopback PostgreSQL instance.
func verifyOfflineRestore(t *testing.T, target, sourceArtifacts string, keys map[string]string, run, action c.UUID, receipt string, project c.UUID) {
	t.Helper()
	if !regexp.MustCompile("^nusa_t27_restore_[a-f0-9]{16}$").MatchString(target) || os.Getenv("PGHOST") != "127.0.0.1" || os.Getenv("PGDATABASE") != "nusa" {
		t.Fatal("refusing non-fixture restore target")
	}
	dest, err := sql.Open("postgres", "sslmode=disable connect_timeout=2 dbname="+target)
	must(t, err)
	defer dest.Close()
	var empty bool
	must(t, dest.QueryRow("SELECT to_regclass('public.offline_activations') IS NULL AND to_regclass('public.runs') IS NULL").Scan(&empty))
	if !empty {
		t.Fatal("restore target is not empty")
	}
	work := t.TempDir()
	dump := filepath.Join(work, "case.dump")
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	runCommand := func(bin string, args ...string) {
		t.Helper()
		out, err := osexec.CommandContext(ctx, bin, args...).CombinedOutput()
		if err != nil {
			t.Fatalf("%s fixture failed: %v: %s", bin, err, out)
		}
	}
	runCommand("pg_dump", "--format=custom", "--file="+dump, "--dbname=nusa")
	runCommand("pg_restore", "--exit-on-error", "--no-owner", "--no-comments", "--dbname="+target, dump)
	root := filepath.Join(work, "evidence")
	must(t, os.Mkdir(root, 0700))
	artifacts, err := os.ReadDir(sourceArtifacts)
	must(t, err)
	for _, file := range artifacts {
		if !file.Type().IsRegular() {
			t.Fatal("unexpected test artifact type")
		}
		data, err := os.ReadFile(filepath.Join(sourceArtifacts, file.Name()))
		must(t, err)
		must(t, os.WriteFile(filepath.Join(root, file.Name()), data, 0600))
	}
	t.Setenv("NUSA_ARTIFACT_DIR", root)
	restoredEvidence, err := evidence.Open(dest)
	must(t, err)
	defer restoredEvidence.Close()
	handler, err := api.New(dest, restoredEvidence, func(context.Context) bool { return true })
	must(t, err)
	token := func(role string) string {
		r := request(handler, "POST", "/api/v1/session", keys[role], nil, nil)
		if r.Code != 201 {
			t.Fatal("restored fixture login failed")
		}
		var out struct{ Token string }
		must(t, json.Unmarshal(r.Body.Bytes(), &out))
		return out.Token
	}
	var bound c.UUID
	var orders, receipts int
	must(t, dest.QueryRow(`SELECT a.task_id,
 (SELECT count(*) FROM public.broker_simulated_orders o JOIN public.broker_dispatch d USING(action_id) WHERE d.run_id=a.run_id),
 (SELECT count(*) FROM public.receipts rc WHERE rc.project_id=a.project_id AND rc.run_id=a.run_id)
 FROM public.offline_activations a WHERE project_id=$1 AND run_id=$2`, project, run).Scan(&bound, &orders, &receipts))
	if bound != planID(run, "purchase") || orders != 1 || receipts != 1 {
		t.Fatal("restored binding/receipt/effect differs")
	}
	execSQL(t, dest, "UPDATE public.run_leases SET expires_at=clock_timestamp()-interval '1 second' WHERE project_id=$1 AND run_id=$2", project, run)
	if claim := request(handler, "POST", "/api/v1/claims", token("worker"), nil, nil); claim.Code != 409 {
		t.Fatal("restored terminal work reclaimed")
	}
	srv := httptest.NewServer(handler)
	defer srv.Close()
	req, err := http.NewRequest("GET", srv.URL+"/api/v1/runs/"+string(run)+"/events", nil)
	must(t, err)
	req.Header.Set("Authorization", "Bearer "+token("owner"))
	result, err := (&http.Client{Timeout: 3 * time.Second}).Do(req)
	must(t, err)
	defer result.Body.Close()
	if result.StatusCode != 200 {
		t.Fatal("restored owner audit unavailable", result.StatusCode)
	}
	scan := bufio.NewScanner(result.Body)
	for scan.Scan() {
		raw, ok := strings.CutPrefix(scan.Text(), "data: ")
		if !ok {
			continue
		}
		var e struct {
			Kind, Status string
			Action       string `json:"action_id"`
			Receipt      string `json:"receipt_ref"`
		}
		must(t, json.Unmarshal([]byte(raw), &e))
		if e.Kind == "outcome.recorded" && e.Status == "VERIFIED" && e.Action == string(action) && e.Receipt == receipt {
			return
		}
	}
	t.Fatal("restored owner audit lacks the exact verified receipt", scan.Err())
}

func execSQL(t *testing.T, db *sql.DB, query string, args ...any) {
	t.Helper()
	_, err := db.Exec(query, args...)
	must(t, err)
}
