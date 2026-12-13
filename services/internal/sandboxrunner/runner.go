// Package sandboxrunner runs broker-selected tools in a WASI guest without host mounts.
package sandboxrunner

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/tetratelabs/wazero"
	"github.com/tetratelabs/wazero/imports/wasi_snapshot_preview1"
)

type Runner struct{ Repository, Revision, WorkspaceRoot, GuestFile string }

type cappedOutput struct{ bytes.Buffer }

func (o *cappedOutput) Write(p []byte) (int, error) {
	if len(p) > 256*1024-o.Len() {
		return 0, errors.New("sandbox output limit exceeded")
	}
	return o.Buffer.Write(p)
}

var fullRevision = regexp.MustCompile("^[0-9a-f]{40}$")

func (r Runner) git(ctx context.Context, args ...string) error {
	cmd := exec.CommandContext(ctx, "git", append([]string{"-c", "core.hooksPath=/dev/null", "-C", r.Repository}, args...)...)
	cmd.Env = []string{"PATH=/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null", "GIT_TERMINAL_PROMPT=0"}
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("sandbox git worktree: %w", err)
	}
	return nil
}

func (r Runner) Run(ctx context.Context, domain, tool, input string) (result string, err error) {
	if !fullRevision.MatchString(r.Revision) || !filepath.IsAbs(r.Repository) || !filepath.IsAbs(r.WorkspaceRoot) || !filepath.IsAbs(r.GuestFile) {
		return "", errors.New("sandbox configuration incomplete")
	}
	if len(input) > 65536 {
		return "", errors.New("oversized tool input")
	}
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	parent, err := os.MkdirTemp(r.WorkspaceRoot, "task-")
	if err != nil {
		return "", err
	}
	defer func() { err = errors.Join(err, os.RemoveAll(parent)) }()
	tree := filepath.Join(parent, "tree")
	if err = r.git(ctx, "worktree", "add", "--no-checkout", "--detach", tree, r.Revision); err != nil {
		return "", err
	}
	defer func() {
		clean, stop := context.WithTimeout(context.Background(), 5*time.Second)
		defer stop()
		err = errors.Join(err, r.git(clean, "worktree", "remove", "--force", tree))
	}()
	module, err := os.ReadFile(r.GuestFile)
	if err != nil {
		return "", err
	}
	var output cappedOutput
	if err = runGuest(ctx, module, domain, tool, input, &output); err != nil {
		return "", err
	}
	path := filepath.Join(parent, "result.json")
	if err = os.WriteFile(path, output.Bytes(), 0600); err != nil {
		return "", err
	}
	actual, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	if err = verify(domain, tool, input, string(actual)); err != nil {
		return "", err
	}
	return string(actual), nil
}

// A single-threaded guest's execution deadline also bounds its CPU time. No
// filesystem, environment, socket listeners or host process APIs are passed.
func runGuest(ctx context.Context, module []byte, domain, tool, input string, output *cappedOutput) error {
	runtime := wazero.NewRuntimeWithConfig(ctx, wazero.NewRuntimeConfigInterpreter().WithMemoryLimitPages(1024).WithCloseOnContextDone(true))
	defer runtime.Close(context.Background())
	if _, err := wasi_snapshot_preview1.Instantiate(ctx, runtime); err != nil {
		return err
	}
	_, err := runtime.InstantiateWithConfig(ctx, module, wazero.NewModuleConfig().WithArgs("domain-guest", domain, tool).WithStdin(strings.NewReader(input)).WithStdout(output))
	return err
}
