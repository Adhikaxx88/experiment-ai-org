package broker

import (
	"encoding/json"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"io"
	"net/http"
	"strings"
)

func (s Service) controlSignal(w http.ResponseWriter, r *http.Request) {
	if r.Method != "POST" {
		w.WriteHeader(405)
		return
	}
	auth := single(r.Header, "Authorization")
	token, ok := strings.CutPrefix(auth, "Bearer ")
	if !ok || token == "" {
		w.WriteHeader(401)
		return
	}
	claims, err := s.IAM.Principal(r.Context(), identity.SecretFromTransport(token))
	if err != nil {
		w.WriteHeader(403)
		return
	}
	var input struct {
		Run  c.UUID `json:"run_id"`
		Task c.UUID `json:"task_id"`
		Key  c.Key  `json:"idempotency_key"`
	}
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096))
	dec.DisallowUnknownFields()
	keyBytes := func() []byte { b, _ := json.Marshal(input.Key); return b }
	if dec.Decode(&input) != nil || dec.Decode(new(any)) != io.EOF || c.Validate("Key", keyBytes()) != nil || !validMessageID(input.Run) || !validMessageID(input.Task) {
		w.WriteHeader(400)
		return
	}
	selectID := `SELECT d.action_id FROM public.broker_dispatch d JOIN public.action_requests a ON a.id=d.action_id WHERE d.project_id=$1 AND d.run_id=$2 AND a.task_id=$3 AND a.actor=$4 AND a.request_key=$5 AND d.state='STARTED'`
	query := "INSERT INTO public.worker_heartbeats(action_id) " + selectID + " ON CONFLICT(action_id) DO UPDATE SET seen_at=clock_timestamp()"
	if r.URL.Path == "/internal/v1/cancel-task" {
		query = "INSERT INTO public.watchdog_incidents(action_id,reason) SELECT action_id,'CANCELLED' FROM (" + selectID + ") owned ON CONFLICT(action_id) DO NOTHING"
	}
	result, err := s.DB.ExecContext(r.Context(), query, claims.Project, input.Run, input.Task, claims.Subject, input.Key)
	if err != nil {
		w.WriteHeader(503)
		return
	}
	n, err := result.RowsAffected()
	if err != nil || n != 1 {
		w.WriteHeader(404)
		return
	}
	w.WriteHeader(204)
}
