package identity

import (
	"context"
	"database/sql"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

// Principal authenticates a request before the Broker persists the action intent.
func (s Service) Principal(ctx context.Context, assertion Secret) (Claims, error) {
	tx, err := s.DB.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return Claims{}, ErrUnavailable
	}
	defer tx.Rollback()
	return authenticate(ctx, tx, assertion)
}

// CheckDispatch repeats the IAM and stored policy/approval checks in the transaction
// that writes the one-shot execution marker. Callers acquire the run lock first.
func (s Service) CheckDispatch(ctx context.Context, tx *sql.Tx, assertion Secret, in Input) (registry.Snapshot, error) {
	cl, err := authenticate(ctx, tx, assertion)
	if err != nil {
		return registry.Snapshot{}, err
	}
	snap, err := s.Catalog.Resolve(ctx, tx, registry.Scope{Tenant: cl.Tenant, Project: cl.Project, Actor: cl.Subject}, in.Request)
	if err != nil {
		return registry.Snapshot{}, ErrDenied
	}
	if _, err = s.approved(ctx, tx, in, snap); err != nil {
		return registry.Snapshot{}, ErrDenied
	}
	if err = audit(ctx, tx, "authorize", "ok", cl, in.ActionID, snap.Versions); err != nil {
		return registry.Snapshot{}, err
	}
	return snap, nil
}
