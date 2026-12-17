package api

import (
	"database/sql"
	"encoding/json"
	"errors"
	"net/http"
	"strconv"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
)

type workerReceiptStatus struct {
	RunID     string `json:"run_id"`
	TaskID    string `json:"task_id"`
	ActionID  string `json:"action_id,omitempty"`
	State     string `json:"state"`
	ReceiptID string `json:"receipt_id,omitempty"`
}

// Scope, lease and verified proof are checked in the same statement snapshot.
// A missing action is uncertain, never authority to submit it again.
func (s *server) receiptStatus(w http.ResponseWriter, r *request) error {
	w.Header().Set("Cache-Control", "no-store")
	h := r.Header.Values("Lease-Generation")
	task := r.PathValue("task")
	if len(h) != 1 || !valid("UUID", task) {
		return invalid
	}
	generation, err := strconv.ParseInt(h[0], 10, 64)
	if err != nil || generation < 1 || strconv.FormatInt(generation, 10) != h[0] {
		return invalid
	}
	const lookup = `SELECT CASE WHEN scope.matches THEN COALESCE(q.id::text,'') ELSE '' END, CASE WHEN d.state='COMPLETED'
 AND ` + evidence.VerifiedDispatchReceipt + `
 AND scope.matches
 AND NOT EXISTS (SELECT FROM public.watchdog_incidents wi
 WHERE wi.action_id=d.action_id AND wi.state<>'RECONCILED')
 THEN d.receipt_id::text ELSE '' END
 FROM public.run_leases l
 JOIN public.subtasks t ON t.run_id=l.run_id AND t.id=$5
 LEFT JOIN public.offline_activations oa ON oa.project_id=l.project_id AND oa.run_id=l.run_id
 LEFT JOIN public.action_requests q ON q.project_id=l.project_id
 AND q.run_id=l.run_id AND q.task_id=t.id AND q.request_key=t.id::text
 LEFT JOIN public.broker_dispatch d ON d.project_id=q.project_id
 AND d.run_id=q.run_id AND d.action_id=q.id
 CROSS JOIN LATERAL (SELECT oa.run_id IS NULL OR
 (oa.task_id=t.id AND oa.actor=q.actor AND oa.mode=$7 AND q.payload=$6::jsonb) AS matches) scope
 WHERE l.project_id=$1 AND l.run_id=$2 AND l.holder=$3
 AND l.generation=$4 AND l.expires_at>clock_timestamp()`
	result := workerReceiptStatus{RunID: string(r.id()), TaskID: task, State: "NEEDS_REVIEW"}
	canonical, err := json.Marshal(c.OfflinePurchaseAction(r.id(), c.UUID(task)))
	if err != nil {
		return err
	}
	err = s.DB.QueryRowContext(r.Context(), lookup, r.Project, r.id(), r.Actor, generation, task, string(canonical), c.OfflinePurchaseMode).Scan(&result.ActionID, &result.ReceiptID)
	if errors.Is(err, sql.ErrNoRows) {
		return denied
	}
	if err != nil {
		return err
	}
	if result.ReceiptID != "" {
		result.State = "COMPLETED"
	}
	return reply(w, http.StatusOK, result)
}
