package api

import (
	"database/sql"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

// iamPrincipal consumes the existing T04 in-memory session, not another
// browser login or a role supplied by the HTTP request. It is the private
// authenticated human boundary for a future IAM control-plane caller.
func (s *server) iamPrincipal(r *request) (registry.Scope,error) {
	if !s.active(r){return registry.Scope{},unauthorized}
	tenant,err:=registry.Human(r.Context(),s.DB,r.Project,r.Actor,r.Role)
	if err!=nil{return registry.Scope{},denied}
	return registry.Scope{Tenant:tenant,Project:r.Project,Actor:r.Actor},nil
}

// Existing T04 approvals for explicitly IAM-enrolled projects must also have
// a current human approver membership. Legacy project/session behavior is
// unchanged; it never grants T09 authorization.
func (s *server) checkIAMApprover(r *request, tx *sql.Tx) error {
	var enrolled,allowed bool
	err:=tx.QueryRowContext(r.Context(),`SELECT EXISTS(SELECT FROM public.iam_projects p WHERE p.project_id=$1),
	EXISTS(SELECT FROM public.iam_humans h JOIN public.identities i
	  ON i.project_id=h.project_id AND i.actor=h.actor AND i.active
	  WHERE h.project_id=$1 AND h.actor=$2 AND h.active AND h.role='approver')`,r.Project,r.Actor).Scan(&enrolled,&allowed)
	if err!=nil{return err}
	if enrolled&&(!allowed||r.Role!="approver"||!s.active(r)){return denied}
	return nil
}
