package api

import (
	"encoding/json"
	"net/http"
)

func (s *server) productBatch(w http.ResponseWriter, r *request) error {
	scope, err := s.iamPrincipal(r)
	if err != nil {
		return err
	}
	tx, err := s.DB.BeginTx(r.Context(), nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if err := s.checkIAMApprover(r, tx); err != nil {
		return err
	}
	var binding, base, tested string
	var members, checks json.RawMessage
	err = tx.QueryRowContext(r.Context(), `SELECT binding,base_sha,tested_sha,members,check_evidence
		FROM public.product_merge_bindings WHERE tenant_id=$1 AND project_id=$2 AND run_id=$3`,
		scope.Tenant, scope.Project, r.id()).Scan(&binding, &base, &tested, &members, &checks)
	if err != nil {
		return err
	}
	tag := "\"" + binding + "\""
	if r.Method == "GET" {
		w.Header().Set("ETag", tag)
		return reply(w, 200, object{"checks": checks, "members": members, "tested_sha": tested, "base_sha": base, "target": "refs/heads/simulated-target"})
	}
	decision, err := r.field("decision", "Key")
	if err != nil || (decision != "APPROVED" && decision != "DENIED") {
		return invalid
	}
	if h := r.Header.Values("If-Match"); len(h) != 1 || h[0] != tag {
		return conflict
	}
	result, err := tx.ExecContext(r.Context(), `INSERT INTO public.product_merge_decisions(project_id,run_id,binding,actor,decision,expires_at)
		VALUES($1,$2,$3,$4,$5,clock_timestamp()+interval '10 minutes') ON CONFLICT DO NOTHING`,
		scope.Project, r.id(), binding, r.Actor, decision)
	if err != nil {
		return err
	}
	n, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if n != 1 {
		return conflict
	}
	if err = tx.Commit(); err != nil {
		return err
	}
	return reply(w, 200, object{"decision": decision, "binding": binding})
}
