package sandboxrunner

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestConcurrentLeases(t *testing.T) {
	root := t.TempDir()
	git := func(args ...string) string {
		t.Helper()
		cmd := exec.Command("git", append([]string{"-C", root}, args...)...)
		b, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("%s: %v", b, err)
		}
		return strings.TrimSpace(string(b))
	}
	git("init", "--quiet")
	git("-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "--allow-empty", "-qm", "base")
	workspace := t.TempDir()
	module := filepath.Join(t.TempDir(), "guest.wasm")
	build := exec.Command("go", "build", "-buildvcs=false", "-trimpath", "-o", module, "../../cmd/domain-guest")
	build.Env = append(os.Environ(), "GOOS=wasip1", "GOARCH=wasm", "CGO_ENABLED=0")
	if b, err := build.CombinedOutput(); err != nil {
		t.Fatalf("guest build: %s: %v", b, err)
	}
	runner := Runner{root, git("rev-parse", "HEAD"), workspace, module}
	for _, tc := range []struct{ name, domain, tool, input, expected string }{
		{"code", "coding", "format-go", `{"source":"package p\nvar n=2"}`, `{"formatted":"package p\n\nvar n = 2\n"}`},
		{"business", "simulated-business", "quote", `{"units":20,"unit_price_cents":4000}`, `{"total_cents":80000}`},
		{"denied", "coding", "quote", `{}`, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			out, err := runner.Run(context.Background(), tc.domain, tc.tool, tc.input)
			if tc.expected == "" {
				if err == nil {
					t.Fatal("unauthorized tool ran")
				}
				return
			}
			if err != nil || out != tc.expected {
				t.Fatalf("output %q error %v", out, err)
			}
		})
	}
	t.Cleanup(func() {
		entries, err := os.ReadDir(workspace)
		if err != nil || len(entries) != 0 {
			t.Errorf("workspace cleanup: %v %v", entries, err)
		}
		if count := strings.Count(git("worktree", "list", "--porcelain"), "worktree "); count != 1 {
			t.Errorf("%d worktrees remain", count)
		}
	})
}
