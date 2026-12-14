package main

import (
	"context"
	"database/sql"
	"fmt"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/knowledge"
	"os"
	"time"
)

func indexKB(mode, target string) error {
	remote, err := knowledge.NewOpenRouter(os.Getenv("NUSA_KB_OPENROUTER_CONFIG"))
	if err != nil {
		return err
	}
	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=3")
	if err != nil {
		return err
	}
	defer db.Close()
	s := knowledge.Store{DB: db, Remote: remote}
	if target == "local" {
		s.Model, err = knowledge.Load(os.Getenv("NUSA_KB_MODEL"), os.Getenv("NUSA_KB_MODEL_SHA256"))
		if err != nil {
			return err
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 80*time.Second)
	defer cancel()
	n, err := s.Index(ctx, mode, target)
	if err == nil {
		fmt.Printf("index %s completed, %d staged chunks\n", mode, n)
	}
	return err
}
