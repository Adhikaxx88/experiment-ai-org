package main

import (
	"context"
	"errors"
	"io"
	"log"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/health"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/telemetry"
)

func env(name, fallback string) string {
	if v, ok := os.LookupEnv(name); ok {
		return v
	}
	return fallback
}

// Operator configuration is deliberately separate from every HTTP request.
// Do not accept CLI arguments, model aliases or secrets from an untrusted worker.
func configured() (*providers.Server, error) {
	switch env("NUSA_CODEX_ENABLED", "0") {
	case "0":
		return providers.NewServer("", nil, nil)
	case "1":
	default:
		return nil, errors.New("invalid enable setting")
	}
	tokenPath := env("NUSA_GATEWAY_TOKEN_FILE", "/run/secrets/gateway_token")
	binary := env("NUSA_CODEX_BINARY", "/usr/local/bin/codex")
	home := env("NUSA_CODEX_HOME", "/gateway-private/codex-home")
	state := env("NUSA_GATEWAY_STATE_DIR", "/gateway-private/jobs")
	for _, p := range []string{tokenPath, binary, home, state} {
		if !filepath.IsAbs(p) || filepath.Clean(p) != p {
			return nil, errors.New("invalid operator path")
		}
	}
	if home == state || strings.HasPrefix(home, state+"/") || strings.HasPrefix(state, home+"/") {
		return nil, errors.New("auth and journal must be separate")
	}
	f, err := os.Open(tokenPath)
	if err != nil {
		return nil, errors.New("service token unavailable")
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() {
		return nil, errors.New("invalid token file")
	}
	raw, err := io.ReadAll(io.LimitReader(f, 259))
	if err != nil || len(raw) > 258 {
		return nil, errors.New("invalid token file")
	}
	token := strings.TrimRight(string(raw), "\r\n")
	if token == "" {
		return nil, errors.New("missing service token")
	}
	models, err := providers.ParseRegistry(env("NUSA_CODEX_MODELS", ""))
	if err != nil {
		return nil, err
	}
	info, err = os.Stat(binary)
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0111 == 0 {
		return nil, errors.New("CLI executable unavailable")
	}
	info, err = os.Lstat(home)
	if err != nil || !info.IsDir() || info.Mode().Perm()&0077 != 0 {
		return nil, errors.New("private CLI home unavailable")
	}
	gate,err:=quota.NewRemote(os.Getenv("NUSA_QUOTA_URL"),token)
	if err!=nil{return nil,errors.New("trusted quota endpoint required")}
	return providers.NewQuotaServer(token,models,providers.Codex{Binary:binary,Home:home},state,gate)
}

func run() error {
	port := env("PORT", "1589")
	n, err := strconv.Atoi(port)
	if err != nil || n < 1 || n > 65535 || strconv.Itoa(n) != port {
		return errors.New("invalid PORT")
	}
	if len(os.Args) == 2 && os.Args[1] == "probe" {
		if !health.Probe(context.Background(), "http://127.0.0.1:"+port) {
			return errors.New("probe failed")
		}
		return nil
	}
	if len(os.Args) != 1 {
		return errors.New("unexpected argument")
	}
	jobs, err := configured()
	if err != nil {
		return err
	}
	server := &http.Server{
		Addr: ":" + port, Handler: telemetry.HTTP(jobs),
		ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 10 * time.Second,
		WriteTimeout: 10 * time.Second, IdleTimeout: 30 * time.Second,
		MaxHeaderBytes: 16 * 1024,
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	done := make(chan error, 1)
	go func() { done <- server.ListenAndServe() }()
	select {
	case <-ctx.Done():
	case err = <-done:
	}
	jobs.Close()
	shutdown, cancel := context.WithTimeout(context.Background(), 12*time.Second)
	defer cancel()
	shutdownErr := server.Shutdown(shutdown)
	if shutdownErr != nil {
		_ = server.Close()
	}
	for !jobs.Idle() {
		select {
		case <-shutdown.Done():
			return errors.New("gateway child cleanup deadline exceeded")
		case <-time.After(20 * time.Millisecond):
		}
	}
	if e := jobs.Release(); e != nil {
		return e
	}
	if err != nil && !errors.Is(err, http.ErrServerClosed) {
		return errors.New("gateway listener failed")
	}
	return shutdownErr
}

func main() {
	// No raw provider output, configuration values, credentials or prompt in logs.
	if err := run(); err != nil {
		log.Print("subscription gateway startup or shutdown failed")
		os.Exit(1)
	}
}
