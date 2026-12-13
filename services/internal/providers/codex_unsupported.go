//go:build !linux

package providers

import "context"

// The supported gateway runtime is a Linux container. Do not silently fall
// back to an unisolated child process on a different operating system.
type Codex struct{ Binary, Home string }

func (Codex) Execute(context.Context, string, Request) (Result, *Problem) {
	return Result{}, &Problem{503, "linux_runtime_required"}
}
