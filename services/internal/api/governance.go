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
