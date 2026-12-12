package main

import (
	"context"
	"os"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/health"
)

func main() {
	gateway, runner := os.Getenv("GATEWAY_URL"), os.Getenv("RUNNER_URL")
	health.Run(func(ctx context.Context) bool {
		return health.Probe(ctx, gateway) && health.Probe(ctx, runner)
	})
}
