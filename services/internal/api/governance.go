package api

import (
	"bytes"
	"encoding/json"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/governance"
	"net/http"
)

func (s *server) governanceChange(w http.ResponseWriter, r *request) error {
	if _, err := s.iamPrincipal(r); err != nil {
		return err
	}
	var in struct {
		Digest     string `json:"digest"`
		Generation int64  `json:"generation"`
	}
	dec := json.NewDecoder(bytes.NewReader(r.raw))
	dec.DisallowUnknownFields()
	if dec.Decode(&in) != nil || !hex64.MatchString(in.Digest) || in.Generation < 1 {
		return invalid
	}
	report, err := governance.Change(r.Context(), s.DB, r.Project, r.Actor, r.PathValue("mode"), c.UUID(r.PathValue("doc")), in.Digest, in.Generation)
	if err != nil {
		return err
	}
	code := 200
	if !report.Passed() {
		code = 422
	}
	return reply(w, code, object{"passed": report.Passed(), "evaluation": report})
}

func (s *server) governanceState(w http.ResponseWriter, r *request) error {
	if _, err := s.iamPrincipal(r); err != nil {
		return err
	}
	base, err := governance.Active(r.Context(), s.DB, r.Project, false)
	if err != nil {
		return err
	}
	rows, err := s.DB.QueryContext(r.Context(), `SELECT h.id,h.generation,h.previous,h.revision,h.owner_actor,h.reason,h.evaluation,prev.policy_digest
 FROM public.governance_history h JOIN public.governance_revisions prev ON prev.project_id=h.project_id AND prev.id=h.previous
 WHERE h.project_id=$1 ORDER BY h.generation DESC LIMIT 100`, r.Project)
	if err != nil {
		return err
	}
	defer rows.Close()
	history := []object{}
	for rows.Next() {
		var id, prev, next, owner, reason, digest string
		var generation int64
		var evidence json.RawMessage
		if err = rows.Scan(&id, &generation, &prev, &next, &owner, &reason, &evidence, &digest); err != nil {
			return err
		}
		history = append(history, object{"id": id, "generation": generation, "previous": prev, "revision": next, "owner": owner, "reason": reason, "evaluation": evidence, "previous_policy_digest": digest})
	}
	if err = rows.Err(); err != nil {
		return err
	}
	return reply(w, 200, object{"revision": base.ID, "generation": base.Generation, "policy_version": base.Engine.Version(), "policy_digest": base.Engine.Digest(), "max_parallel": base.Parallel, "history": history})
}
func (s *server) governanceProposal(w http.ResponseWriter, r *request) error {
	if _, err := s.iamPrincipal(r); err != nil {
		return err
	}
	var base, kind, reason, digest, evidence string
	var generation int64
	var raw []byte
	err := s.DB.QueryRowContext(r.Context(), "SELECT base,generation,kind,recommendation,candidate,digest,evidence_action FROM public.learning_proposals WHERE project_id=$1 AND id=$2", r.Project, r.PathValue("doc")).Scan(&base, &generation, &kind, &reason, &raw, &digest, &evidence)
	if err != nil {
		return err
	}
	return reply(w, 200, object{"base": base, "generation": generation, "kind": kind, "recommendation": reason, "candidate": json.RawMessage(raw), "digest": digest, "evidence_action": evidence})
}
