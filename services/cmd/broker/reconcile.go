package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"os"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/broker"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

func reconcile(ids []string) error {
	for _, id := range ids {
		b, _ := json.Marshal(id)
		if c.Validate("UUID", b) != nil {
			return c.ErrInvalid
		}
	}
	db, err := sql.Open("postgres", "sslmode=disable connect_timeout=2")
	if err != nil {
		return err
	}
	defer db.Close()
	var token string
	if path := os.Getenv("NUSA_GATEWAY_TOKEN_FILE"); path != "" {
		token, err = quota.ReadToken(path)
		if err != nil {
			return err
		}
	}
	s, err := broker.Open(db, os.Getenv("GATEWAY_URL"), token)
	if err != nil {
		return err
	}
	defer s.Evidence.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	res, err := s.Reconcile(ctx, c.UUID(ids[0]), c.UUID(ids[1]), c.UUID(ids[2]))
	if err != nil {
		return err
	}
	return json.NewEncoder(os.Stdout).Encode(res)
}
