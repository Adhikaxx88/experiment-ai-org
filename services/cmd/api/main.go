package main

import (
	"context"
	"database/sql"
	"log"
	"os"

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
	health.Run(func(ctx context.Context) bool {
		var ready bool
		return db.QueryRowContext(ctx, string(query)).Scan(&ready) == nil && ready
	})
}
