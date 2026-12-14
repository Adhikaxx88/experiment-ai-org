package main

import (
	"context"
	"database/sql"
	"log"
	"net/http"
	"os"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/api"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/health"
	_ "github.com/lib/pq"
)

func main() {
	// Same read-only query as migration.upgrade and the FastAPI compatibility probe.
	query, err := os.ReadFile("backend/schema_ready.sql")
	if err != nil {
		log.Fatal(err)
	}
	// PGHOST, PGDATABASE, PGUSER and PGPASSWORD are set only for the application role.
	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=2")
	if err != nil {
		log.Fatal("cannot configure database")
	}
	defer db.Close()
	db.SetMaxOpenConns(4)
	audit, err := evidence.Open(db)
	if err != nil {
		log.Fatal("private evidence storage unavailable")
	}
	defer audit.Close()
	if audit.Probe() != nil {
		log.Fatal("private evidence storage not writable")
	}
	port := os.Getenv("PORT")
	if port == "" {
		log.Fatal("PORT is required")
	}
	if len(os.Args) == 2 && os.Args[1] == "probe" {
		if !health.Probe(context.Background(), "http://127.0.0.1:"+port) {
			os.Exit(1)
		}
		return
	}
	h, err := api.New(db, audit, func(ctx context.Context) bool {
		var ready bool
		return db.QueryRowContext(ctx, string(query)).Scan(&ready) == nil && ready
	})
	if err != nil {
		log.Fatal("invalid API configuration")
	}
	addr := ":" + port
	if len(os.Args) == 2 && os.Args[1] == "loopback" {
		addr = "127.0.0.1" + addr
	}
	server := http.Server{Addr: addr, Handler: h, ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 8 * time.Second, WriteTimeout: 30 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 16384}
	log.Fatal(server.ListenAndServe())
}
