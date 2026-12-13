package sandboxrunner

import (
	"context"
	"errors"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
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

func TestGuestBoundaries(t *testing.T) {
	path := filepath.Join(t.TempDir(), "probe.wasm")
	cmd := exec.Command("go", "build", "-buildvcs=false", "-o", path, "./testdata/probe")
	cmd.Env = append(os.Environ(), "GOOS=wasip1", "GOARCH=wasm", "CGO_ENABLED=0")
	if b, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("build: %s %v", b, err)
	}
	module, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	sentinel := filepath.Join(t.TempDir(), "neighbor")
	if err = os.WriteFile(sentinel, []byte("private"), 0600); err != nil {
		t.Fatal(err)
	}
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	for _, mode := range []string{"io", "memory", "cpu"} {
		t.Run(mode, func(t *testing.T) {
			timeout := 3 * time.Second
			if mode == "cpu" {
				timeout = time.Second
			}
			ctx, cancel := context.WithTimeout(context.Background(), timeout)
			defer cancel()
			var out cappedOutput
			err := runGuest(ctx, module, "probe", mode, sentinel+"\n"+listener.Addr().String(), &out)
			switch mode {
			case "io":
				if err != nil || out.String() != "denied" {
					t.Fatalf("I/O boundaries: %q %v", out.String(), err)
				}
			case "memory":
				if err == nil || errors.Is(ctx.Err(), context.DeadlineExceeded) {
					t.Fatalf("expected memory limit: %v", err)
				}
			case "cpu":
				if err == nil || !errors.Is(ctx.Err(), context.DeadlineExceeded) {
					t.Fatalf("expected deadline: %v", err)
				}
			}
		})
	}
	b, err := os.ReadFile(sentinel)
	if err != nil || string(b) != "private" {
		t.Fatal("neighbor modified")
	}
}
