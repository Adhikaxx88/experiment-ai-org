package main

import (
	"context"
	"database/sql"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/broker"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	"log"
	"os"
	"os/signal"
	"syscall"
	"time"
)

func supervise() error {
	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=2")
	if err != nil {
		return err
	}
	defer db.Close()
	w := broker.Watchdog{DB: db, Stall: 30 * time.Second}
	if path := os.Getenv("NUSA_GATEWAY_TOKEN_FILE"); path != "" {
		token, err := quota.ReadToken(path)
		if err != nil {
			return err
		}
		w.Jobs, err = providers.NewClient(os.Getenv("GATEWAY_URL"), token)
		if err != nil {
			return err
		}
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, syscall.SIGINT)
	defer stop()
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	for {
		if err := w.Step(ctx); err != nil && ctx.Err() == nil {
			log.Print("watchdog inspection incomplete; retaining durable incident")
		}
		select {
		case <-ctx.Done():
			return nil
		case <-tick.C:
		}
	}
}
