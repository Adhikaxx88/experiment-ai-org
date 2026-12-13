package api

import (
	"database/sql"
	"errors"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

// iamPrincipal reuses the T04 session; no duplicate human authentication.
func (s *server) iamPrincipal(r *request) (registry.Scope, error) {
	if !s.active(r) {
		return registry.Scope{}, unauthorized
	}
	tenant, err := registry.Human(r.Context(), s.DB, r.Project, r.Actor, r.Role)
	if err != nil {
		return registry.Scope{}, denied
	}
	return registry.Scope{Tenant: tenant, Project: r.Project, Actor: r.Actor}, nil
}

// For enrolled projects, hold current approver membership stable through
// the existing T04 approval transaction. Legacy projects remain compatible.
func (s *server) checkIAMApprover(r *request, tx *sql.Tx) error {
	var enrolled bool
	if err := tx.QueryRowContext(r.Context(),
		"SELECT EXISTS(SELECT FROM public.iam_projects WHERE project_id=$1)", r.Project).Scan(&enrolled); err != nil {
		return err
	}
	if !enrolled {
		return nil
	}
	if r.Role != "approver" || !s.active(r) {
		return denied
	}
	var one int
	err := tx.QueryRowContext(r.Context(), `SELECT 1 FROM public.iam_humans h
		JOIN public.identities i ON i.project_id=h.project_id AND i.actor=h.actor AND i.active
		WHERE h.project_id=$1 AND h.actor=$2 AND h.active AND h.role='approver'
		FOR SHARE OF h,i`, r.Project, r.Actor).Scan(&one)
	if errors.Is(err, sql.ErrNoRows) {
		return denied
	}
	return err
}
