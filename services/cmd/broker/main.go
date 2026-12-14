package main

import (
	"context"
	"database/sql"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/broker"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/governance"
	"log"
	"net/http"
	"os"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/health"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	_ "github.com/lib/pq"
)

func main() {
	if len(os.Args) == 4 && os.Args[1] == "kb-index" {
		if err := indexKB(os.Args[2], os.Args[3]); err != nil {
			log.Fatal("KB index operation failed: ", err)
		}
		return
	}
	if len(os.Args) == 3 && os.Args[1] == "governance-init" {
		raw, err := os.ReadFile(os.Getenv("NUSA_BROKER_POLICY_FILE"))
		if err != nil {
			log.Fatal("cannot read trusted baseline")
		}
		db, err := sql.Open("postgres", "sslmode=disable connect_timeout=2")
		if err != nil {
			log.Fatal("cannot open database")
		}
		defer db.Close()
		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		if err = governance.Bootstrap(ctx, db, c.UUID(os.Args[2]), raw); err != nil {
			log.Fatal("governance bootstrap failed")
		}
		return
	}
	if len(os.Args) > 1 && (os.Args[1] == "kb-stage" || os.Args[1] == "kb-expire") {
		if err := knowledgeAdmin(os.Args[1:]); err != nil {
			log.Fatal("KB operation failed: ", err)
		}
		return
	}
	if len(os.Args) == 2 && os.Args[1] == "watchdog" {
		if err := supervise(); err != nil {
			log.Fatal("watchdog startup failed")
		}
		return
	}
	if len(os.Args) == 5 && os.Args[1] == "reconcile" {
		if err := reconcile(os.Args[2:]); err != nil {
			log.Fatal("broker reconciliation incomplete")
		}
		return
	}
	if len(os.Args) > 1 && !(len(os.Args) == 2 && os.Args[1] == "probe") {
		if len(os.Args) != 2 || (os.Args[1] != "configure-run" && os.Args[1] != "configure-agent") {
			log.Fatal("expected configure-run or configure-agent")
		}
		db, err := sql.Open("postgres", "sslmode=disable connect_timeout=2")
		if err != nil {
			log.Fatal("cannot configure quota database")
		}
		defer db.Close()
		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		if err := provision(ctx, db, os.Args[1], os.Stdin); err != nil {
			log.Fatal("quota configuration failed: ", err)
		}
		return
	}
	gateway, runner := os.Getenv("GATEWAY_URL"), os.Getenv("RUNNER_URL")
	ready := func(ctx context.Context) bool { return health.Probe(ctx, gateway) && health.Probe(ctx, runner) }
	runtimeEnabled := os.Getenv("NUSA_BROKER_RUNTIME")
	if runtimeEnabled != "" && runtimeEnabled != "0" && runtimeEnabled != "1" {
		log.Fatal("invalid runtime setting")
	}
	if runtimeEnabled == "1" && os.Getenv("NUSA_QUOTA_ENABLED") != "1" {
		log.Fatal("runtime requires quota")
	}
	switch os.Getenv("NUSA_QUOTA_ENABLED") {
	case "", "0":
		health.Run(ready)
		return
	case "1":
	default:
		log.Fatal("invalid quota configuration")
	}

	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=2")
	if err != nil {
		log.Fatal("cannot configure quota database")
	}
	defer db.Close()
	db.SetMaxOpenConns(4)
	db.SetMaxIdleConns(2)
	var h, actions http.Handler
	var token string
	if os.Getenv("NUSA_GATEWAY_TOKEN_FILE") != "" || runtimeEnabled != "1" {
		token, err = quota.ReadToken(os.Getenv("NUSA_GATEWAY_TOKEN_FILE"))
		if err != nil {
			log.Fatal("invalid quota service credential")
		}
		h, err = quota.NewHandler(quota.Ledger{DB: db}, token)
		if err != nil {
			log.Fatal("invalid quota handler")
		}
	}
	if runtimeEnabled == "1" {
		s, err := broker.Open(db, gateway, token)
		if err != nil {
			log.Fatal("invalid runtime broker configuration")
		}
		defer s.Evidence.Close()
		actions = s
	}
	health.RunWithActions(func(ctx context.Context) bool {
		var ok bool
		return db.QueryRowContext(ctx, "SELECT to_regclass('gateway_t09.call_quota_reservations') IS NOT NULL").Scan(&ok) == nil && ok && ready(ctx)
	}, h, actions)
}
