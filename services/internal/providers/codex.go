//go:build linux

package providers

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

// Codex invokes the existing bridge's official non-interactive CLI contract.
// Binary and Home are trusted operator configuration, never request fields.
type Codex struct{ Binary, Home string }
type bounded struct {
	buf bytes.Buffer
	max int
}

func (b *bounded) Write(p []byte) (int, error) {
	if b.buf.Len()+len(p) > b.max {
		return 0, errors.New("child output limit")
	}
	return b.buf.Write(p)
}
func child(ctx context.Context, binary, cwd, home string, args []string, input string, limit int) ([]byte, []byte, error) {
	cmd := exec.CommandContext(ctx, binary, args...)
	cmd.Dir = cwd
	cmd.Env = []string{"PATH=/usr/local/bin:/usr/bin:/bin", "HOME=" + cwd, "CODEX_HOME=" + home, "LANG=C.UTF-8", "NO_COLOR=1"}
	cmd.Stdin = strings.NewReader(input)
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	cmd.Cancel = func() error {
		e := syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		if e == syscall.ESRCH {
			return os.ErrProcessDone
		}
		return e
	}
	cmd.WaitDelay = 2 * time.Second
	out, errout := &bounded{max: limit}, &bounded{max: 65536}
	cmd.Stdout = out
	cmd.Stderr = errout
	e := cmd.Start()
	if e != nil {
		return nil, nil, e
	}
	e = cmd.Wait()
	_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
	return out.buf.Bytes(), errout.buf.Bytes(), e
}
func (c Codex) Execute(ctx context.Context, model string, r Request) (Result, *Problem) {
	var zero Result
	if !filepath.IsAbs(c.Binary) || !filepath.IsAbs(c.Home) {
		return zero, &Problem{503, "codex_unavailable"}
	}
	cwd, e := os.MkdirTemp("", "nusa-codex-")
	if e != nil {
		return zero, &Problem{503, "workspace_unavailable"}
	}
	defer os.RemoveAll(cwd)
	auth := []string{"-c", `forced_login_method="chatgpt"`, "-c", `cli_auth_credentials_store="file"`}
	loginCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	args := append([]string{"login"}, auth...)
	args = append(args, "status")
	out, diag, e := child(loginCtx, c.Binary, cwd, c.Home, args, "", 65536)
	cancel()
	if e != nil || strings.TrimSpace(string(out)) != "Logged in using ChatGPT" && strings.TrimSpace(string(diag)) != "Logged in using ChatGPT" {
		return zero, &Problem{503, "codex_chatgpt_login_required"}
	}
	args = append([]string{"exec"}, auth...)
	args = append(args, "-c", `model_provider="openai"`, "-c", `approval_policy="never"`, "-c", `web_search="disabled"`, "-c", "agents.enabled=false", "-c", "mcp_servers={}")
	for _, feature := range []string{"shell_tool", "unified_exec", "apps", "hooks", "plugins", "view_image", "request_permissions_tool", "browser_use", "in_app_browser", "computer_use", "code_mode_host"} {
		args = append(args, "--disable", feature)
	}
	args = append(args, "--sandbox", "read-only", "--ignore-user-config", "--ignore-rules", "--ephemeral", "--skip-git-repo-check", "--color", "never", "--json", "--model", model)
	if len(r.Schema) != 0 {
		path := filepath.Join(cwd, "schema.json")
		if os.WriteFile(path, r.Schema, 0600) != nil {
			return zero, &Problem{503, "schema_write_failed"}
		}
		args = append(args, "--output-schema", path)
	}
	args = append(args, "-")
	out, diag, e = child(ctx, c.Binary, cwd, c.Home, args, r.Prompt, 1048576)
	result, problem := parseEvents(out, r.MaxOutputBytes)
	if problem != nil && problem.HTTP == 429 {
		return zero, problem
	}
	if e != nil {
		// Never inspect agent message text for rate-limit/login classification.
		diagnostic := strings.ToLower(string(diag))
		if strings.Contains(diagnostic, "rate limit") || strings.Contains(diagnostic, "429 too many requests") {
			return zero, &Problem{429, "provider_rate_limited"}
		}
		if strings.Contains(diagnostic, "401 unauthorized") || strings.Contains(diagnostic, "login required") {
			return zero, &Problem{503, "codex_chatgpt_login_required"}
		}
		return zero, &Problem{502, "codex_failed"}
	}
	return result, problem
}

type event struct {
	Type string `json:"type"`
	Item struct {
		Type string `json:"type"`
		Text string `json:"text"`
	} `json:"item"`
	Usage   *Usage          `json:"usage"`
	Error   json.RawMessage `json:"error"`
	Message string          `json:"message"`
}

func parseEvents(data []byte, max int) (Result, *Problem) {
	var res Result
	var started, done bool
	bad := func() (Result, *Problem) { return Result{}, &Problem{502, "invalid_codex_output"} }
	scanner := bufio.NewScanner(bytes.NewReader(data))
	scanner.Buffer(make([]byte, 4096), 1048576)
	for scanner.Scan() {
		line := scanner.Bytes()
		if len(bytes.TrimSpace(line)) == 0 {
			continue
		}
		var v event
		if !strictJSON(line) || json.Unmarshal(line, &v) != nil || done {
			return bad()
		}
		switch v.Type {
		case "thread.started":
		case "turn.started":
			if started {
				return bad()
			}
			started = true
		case "item.started", "item.updated", "item.completed":
			if !started {
				return bad()
			}
			switch v.Item.Type {
			case "agent_message":
				if v.Type == "item.completed" {
					res.OutputText = v.Item.Text
				}
			case "reasoning":
			default:
				return Result{}, &Problem{502, "unexpected_cli_item"}
			}
		case "turn.completed":
			if !started {
				return bad()
			}
			done = true
			res.Usage = v.Usage
		case "turn.failed", "error":
			// Match only diagnostics from explicit CLI error events, never output messages.
			diagnostic := strings.ToLower(v.Message + " " + string(v.Error))
			if strings.Contains(diagnostic, "rate limit") || strings.Contains(diagnostic, "429 too many requests") {
				return Result{}, &Problem{429, "provider_rate_limited"}
			}
			if strings.Contains(diagnostic, "401 unauthorized") || strings.Contains(diagnostic, "login required") {
				return Result{}, &Problem{503, "codex_chatgpt_login_required"}
			}
			return Result{}, &Problem{502, "codex_failed"}
		default:
			return bad()
		}
	}
	if scanner.Err() != nil || !done || strings.TrimSpace(res.OutputText) == "" || len(res.OutputText) > max {
		return bad()
	}
	if res.Usage != nil && (negative(res.Usage.InputTokens) || negative(res.Usage.OutputTokens) || negative(res.Usage.CachedInputTokens)) {
		return bad()
	}
	return res, nil
}

func negative(n *int64) bool { return n != nil && *n < 0 }

var _ io.Writer = (*bounded)(nil)
