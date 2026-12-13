package broker

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http/httptest"
	"os"
	osexec "os/exec"
	"path/filepath"
	"strings"
	"testing"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

func TestMarbleBoundJudge(t *testing.T) {
	python := os.Getenv("NUSA_MARBLE_TEST_PYTHON")
	if python == "" {
		t.Skip("requires disposable database and evaluator Python")
	}
	f := setupOperation(t, 0, "model.generate")
	model := &fakeModel{}
	private := t.TempDir()
	must(t, os.Chmod(private, 0700))
	bearer := strings.Repeat("s", 40)
	gateway, err := providers.NewQuotaServer(bearer, map[string]string{"small": "fake-codex"}, model, private, quota.Ledger{DB: f.db})
	must(t, err)
	defer func() { gateway.Close(); _ = gateway.Release() }()
	edge := httptest.NewServer(gateway)
	defer edge.Close()
	f.handler.Gateway, err = providers.NewClient(edge.URL, bearer)
	must(t, err)
	broker := httptest.NewServer(f.handler)
	defer broker.Close()
	prompt := "private approved content"
	canonical, _ := json.Marshal(prompt)
	digest := sha256.Sum256(canonical)
	key := hex.EncodeToString(digest[:])
	f.action.IdempotencyKey = "marble-judge-smoke"
	f.action.Args.InputRefs = []c.Key{c.Key(key)}
	_, err = f.db.Exec("INSERT INTO public.broker_inputs(project_id,run_id,tool,resource,refs,operation,content,expires_at) VALUES($1,$2,$3,$4,ARRAY[$5],'model.generate',$6,now()+interval '10 minutes')", f.project, f.action.RunID, f.action.Tool, f.action.Resource, key, prompt)
	must(t, err)
	entry := map[string]any{"grant": f.grant, "action": f.action, "assertion_env": "MARBLE_TEST_ASSERTION", "versions": map[string]string{"Nusa-Agent-Version": "1", "Nusa-Tool-Version": "1", "Nusa-Model-Version": "1", "Nusa-Resource-Version": "1"}}
	bindings := t.TempDir()
	must(t, os.WriteFile(filepath.Join(bindings, key+".json"), wire(t, entry), 0600))
	code := `import sys, psycopg
from pathlib import Path
from uuid import UUID
from benchmarks.judge_binding import BoundJudge
address, directory, project, run, actor = sys.argv[1:]
with psycopg.connect(autocommit=True) as db:
    judge = BoundJudge(db,Path(directory),address,project,run,actor)
    result, receipt = judge("private approved content")
    assert result == "simulated model result" and UUID(receipt)
    try:
        judge("changed judge prompt")
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("changed prompt executed")
`
	cmd := osexec.Command(python, "-c", code, strings.TrimPrefix(broker.URL, "http://"), bindings, string(f.project), string(f.action.RunID), string(f.action.Actor))
	cmd.Dir = "../../.."
	cmd.Env = append(os.Environ(), "MARBLE_TEST_ASSERTION="+f.assertion)
	if output, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("bound judge: %v %s", err, output)
	}
	if model.calls.Load() != 1 {
		t.Fatal("unexpected number of judge calls", model.calls.Load())
	}
}
