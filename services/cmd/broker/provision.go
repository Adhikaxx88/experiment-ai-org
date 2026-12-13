package main

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"io"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

// provision is reachable only by invoking the broker binary with database access.
// Gateway and worker HTTP credentials cannot configure either budget.
func provision(ctx context.Context, db *sql.DB, operation string, input io.Reader) error {
	const maxBytes = 4096
	body, err := io.ReadAll(io.LimitReader(input, maxBytes+1))
	if err != nil || len(body) > maxBytes {
		return errors.New("invalid quota configuration input")
	}
	var request struct {
		Scope  quota.Scope  `json:"scope"`
		Limits quota.Limits `json:"limits"`
	}
	decoder := json.NewDecoder(bytes.NewReader(body))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&request) != nil || decoder.Decode(new(interface{})) != io.EOF {
		return errors.New("invalid quota configuration input")
	}
	ledger := quota.Ledger{DB: db}
	switch operation {
	case "configure-run":
		return ledger.ConfigureRun(ctx, request.Scope, request.Limits)
	case "configure-agent":
		return ledger.ConfigureAgent(ctx, request.Scope, request.Limits)
	default:
		return errors.New("unknown quota configuration operation")
	}
}
