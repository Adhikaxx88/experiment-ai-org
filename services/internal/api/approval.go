package api

import (
	"net/http"
	"strconv"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

func (s *server) heartbeat(w http.ResponseWriter, r *request) error {
	h := r.Header.Values("Lease-Generation")
	if len(h) != 1 {
		return invalid
	}
	gen, err := strconv.ParseInt(h[0], 10, 64)
	if err != nil || gen < 1 || strconv.FormatInt(gen, 10) != h[0] {
		return invalid
	}
	var status string
	var until time.Time
	err = s.DB.QueryRowContext(r.Context(), `UPDATE public.run_leases l SET expires_at=clock_timestamp()+interval '30 seconds'
 FROM public.runs r WHERE l.project_id=$1 AND l.run_id=$2 AND l.holder=$3 AND l.generation=$4
 AND r.id=l.run_id AND r.project_id=l.project_id AND l.expires_at>clock_timestamp()
 RETURNING upper(r.status),l.expires_at`, r.Project, r.id(), r.Actor, gen).Scan(&status, &until)
	if err != nil {
		return err
	}
	if status == "SUCCEEDED" {
		status = "COMPLETED"
	}
	return reply(w, 200, object{"status": status, "expires_at": until})
}

func (s *server) approval(w http.ResponseWriter, r *request) error {
	ctx := r.Context()
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var state string
	err = tx.QueryRowContext(ctx, `SELECT r.status FROM public.runs r JOIN public.cases cs
 ON cs.run_id=r.id AND cs.project_id=r.project_id WHERE r.project_id=$1 AND r.id=$2 FOR UPDATE OF r,cs`, r.Project, r.id()).Scan(&state)
	if err != nil {
		return err
	}
	if err = s.checkIAMApprover(r, tx); err != nil {
		return err
	}
	action := r.PathValue("action")
	var hash, policy, status string
	var raw []byte
	var expiry time.Time
	// Require the original audited payload and policy, not just a caller's
	// knowledge of the approval UUID. Hold identity stable through commit.
	err = tx.QueryRowContext(ctx, `SELECT encode(a.binding_hash,'hex'),a.expires_at,d.policy_version,q.payload,a.status
 FROM public.approvals a JOIN public.action_requests q ON q.id=a.action_id
 JOIN public.identities i ON i.project_id=q.project_id AND i.actor=q.actor
 JOIN public.action_decisions d ON d.action_id=q.id
 JOIN public.run_events e ON e.action_id=q.id AND e.kind='decision.recorded' AND e.schema_version=1
 WHERE a.project_id=$1 AND a.run_id=$2 AND a.action_id=$3 AND i.active AND i.human_owner=$4
 AND e.status='REQUIRE_APPROVAL' AND e.approval_hash=a.binding_hash
 AND e.policy_version=public.audit_label(d.policy_version)
 AND e.intent_hash=sha256(convert_to(q.payload::text,'UTF8'))
 AND a.binding_hash=sha256(convert_to(jsonb_build_array(q.payload,d.policy_version)::text,'UTF8'))
 FOR UPDATE OF a FOR SHARE OF q,d,i`, r.Project, r.id(), action, r.Actor).Scan(&hash, &expiry, &policy, &raw, &status)
	if err != nil {
		return err
	}
	if r.Method == "GET" && (state != "waiting_approval" || status != "HOLD") {
		return conflict
	}
	payload, err := c.Decode[c.ActionRequest](raw)
	if err != nil {
		return err
	}
	tag := "\"" + hash + "\""
	if r.Method == "GET" {
		w.Header().Set("ETag", tag)
		return reply(w, 200, object{"action_id": action, "request": payload, "policy_version": policy, "expires_at": expiry, "binding_hash": hash})
	}
	answer, err := r.field("decision", "Key")
	if err != nil || answer != "APPROVED" && answer != "DENIED" && answer != "REVOKED" {
		return invalid
	}
	if h := r.Header.Values("If-Match"); len(h) != 1 || h[0] != tag {
		return conflict
	}
	if answer == "REVOKED" {
		if state != "running" || status != "APPROVED" {
			return conflict
		}
		res, err := tx.ExecContext(ctx, `INSERT INTO public.broker_revocations(action_id,actor)
SELECT a.action_id,$2 FROM public.approvals a WHERE a.action_id=$1 AND a.expires_at>clock_timestamp()
AND NOT EXISTS(SELECT FROM public.broker_dispatch d WHERE d.action_id=a.action_id AND d.state IN ('COMPLETED','QUOTA_EXHAUSTED'))
ON CONFLICT DO NOTHING`, action, r.Actor)
		if err != nil {
			return err
		}
		n, err := res.RowsAffected()
		if err != nil {
			return err
		}
		if n != 1 {
			return conflict
		}
		if err = setState(r, tx, r.id(), "failed"); err != nil {
			return err
		}
		if err = tx.Commit(); err != nil {
			return err
		}
		return reply(w, 200, object{"decision": "REVOKED"})
	}
	if state != "waiting_approval" || status != "HOLD" {
		return conflict
	}
	var actual string
	err = tx.QueryRowContext(ctx, `UPDATE public.approvals SET status=CASE WHEN expires_at<=clock_timestamp()
 THEN 'EXPIRED' ELSE $2 END WHERE action_id=$1 AND status='HOLD' RETURNING status`, action, answer).Scan(&actual)
	if err != nil {
		return err
	}
	next := "failed"
	if actual == "APPROVED" {
		next = "running"
	}
	if err = setState(r, tx, r.id(), next); err != nil {
		return err
	}
	if err = tx.Commit(); err != nil {
		return err
	}
	if actual == "EXPIRED" {
		return conflict
	}
	return reply(w, 200, object{"decision": actual})
}

// List only pending references assigned to this human. GET by action
// rechecks the binding before disclosing the actual request.
func (s *server) pending(w http.ResponseWriter, r *request) error {
	rows, err := s.DB.QueryContext(r.Context(), `SELECT a.run_id,a.action_id,a.expires_at
 FROM public.approvals a JOIN public.action_requests q ON a.action_id=q.id
 JOIN public.identities i ON i.project_id=q.project_id AND i.actor=q.actor
 JOIN public.runs r ON r.id=a.run_id
 WHERE a.project_id=$1 AND i.human_owner=$2 AND i.active AND a.status='HOLD'
 AND r.status='waiting_approval' AND a.expires_at>clock_timestamp()
 AND (NOT EXISTS(SELECT FROM public.iam_projects ip WHERE ip.project_id=a.project_id)
 OR EXISTS(SELECT FROM public.iam_humans h JOIN public.identities hi ON hi.project_id=h.project_id AND hi.actor=h.actor AND hi.active
 WHERE h.project_id=a.project_id AND h.actor=$2 AND h.active AND h.role='approver'))
 ORDER BY a.expires_at,a.action_id LIMIT 100`, r.Project, r.Actor)
	if err != nil {
		return err
	}
	defer rows.Close()
	list := []object{}
	for rows.Next() {
		var run, action c.UUID
		var until time.Time
		if err = rows.Scan(&run, &action, &until); err != nil {
			return err
		}
		list = append(list, object{"run_id": run, "action_id": action, "expires_at": until})
	}
	if err = rows.Err(); err != nil {
		return err
	}
	return reply(w, 200, list)
}
