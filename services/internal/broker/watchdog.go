package broker

import (
	"context"
	"database/sql"
	"errors"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
)

type JobControl interface {
	Get(context.Context, string) (providers.Job, error)
	Cancel(context.Context, string) (providers.Job, error)
}

type Watchdog struct {
	DB    *sql.DB
	Jobs  JobControl
	Stall time.Duration
}

// Step first commits the incident. Network access cannot delay the durable admission fence.
func (w Watchdog) Step(ctx context.Context) error {
	if w.Stall < time.Second || w.Stall > time.Hour {
		return errors.New("invalid stall timeout")
	}
	_, err := w.DB.ExecContext(ctx, `INSERT INTO public.watchdog_incidents(action_id,reason)
 SELECT action_id,reason FROM (
 SELECT d.action_id,CASE WHEN rev.action_id IS NOT NULL THEN 'REVOKED'
 WHEN r.status IN ('stopping','cancelled','failed') OR EXISTS(SELECT FROM public.watchdog_incidents prior JOIN public.broker_dispatch stopped ON stopped.action_id=prior.action_id WHERE stopped.run_id=d.run_id AND stopped.action_id<>d.action_id AND prior.state<>'RECONCILED') THEN 'CANCELLED'
 WHEN LEAST(q.deadline,ag.deadline,d.created_at+interval '75 seconds')<=clock_timestamp() THEN 'DEADLINE'
 WHEN COALESCE(h.seen_at,d.created_at)<clock_timestamp()-$1*interval '1 second' THEN 'STALLED' END reason
 FROM public.broker_dispatch d JOIN public.runs r ON r.id=d.run_id AND r.project_id=d.project_id
 JOIN gateway_t09.call_quota_runs q ON q.run_id=d.run_id AND q.project_id=d.project_id JOIN public.action_requests a ON a.id=d.action_id
 JOIN gateway_t09.call_quota_agents ag ON ag.run_id=d.run_id AND ag.project_id=d.project_id AND ag.agent_id=a.actor
 LEFT JOIN public.worker_heartbeats h ON h.action_id=d.action_id LEFT JOIN public.broker_revocations rev ON rev.action_id=d.action_id
 WHERE d.state IN ('STARTED','NEEDS_REVIEW')) stalled WHERE reason IS NOT NULL
 ON CONFLICT(action_id) DO NOTHING`, int(w.Stall.Seconds()))
	if err != nil {
		return err
	}
	// Claim one due inspection. The lease expires if this process stops after claiming.
	var id, run c.UUID
	var external sql.NullString
	err = w.DB.QueryRowContext(ctx, `WITH due AS (SELECT action_id FROM public.watchdog_incidents WHERE state IN('NEEDS_REVIEW','CANCELLING')
 AND next_check<=clock_timestamp() ORDER BY next_check,action_id LIMIT 1 FOR UPDATE SKIP LOCKED)
 UPDATE public.watchdog_incidents w SET inspected_at=clock_timestamp(),next_check=clock_timestamp()+interval '5 seconds'
 FROM due,public.broker_dispatch d WHERE w.action_id=due.action_id AND d.action_id=w.action_id RETURNING w.action_id,d.run_id,d.external_ref`).Scan(&id, &run, &external)
	if errors.Is(err, sql.ErrNoRows) {
		return nil
	}
	if err != nil {
		return err
	}
	_, err = w.DB.ExecContext(ctx, "UPDATE public.broker_dispatch SET state='NEEDS_REVIEW' WHERE action_id=$1 AND state='STARTED'", id)
	if err != nil {
		return err
	}
	if !external.Valid || w.Jobs == nil {
		return nil
	}
	call, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	job, err := w.Jobs.Get(call, external.String)
	if err != nil {
		return err
	}
	if job.ID != external.String || job.RunID != string(run) || job.RequestID != string(id) {
		return errors.New("watchdog job binding mismatch")
	}
	state := "NEEDS_REVIEW"
	switch job.Status {
	case "running":
		job, err = w.Jobs.Cancel(call, external.String)
		if err != nil {
			return err
		}
		if job.ID != external.String || job.RunID != string(run) || job.RequestID != string(id) {
			return errors.New("cancel binding mismatch")
		}
		fallthrough
	case "cancelling":
		state = "CANCELLING"
	case "cancelled", "timed_out":
		state = "CANCELLED"
	}
	_, err = w.DB.ExecContext(ctx, "UPDATE public.watchdog_incidents SET state=$2 WHERE action_id=$1 AND state IN('NEEDS_REVIEW','CANCELLING')", id, state)
	return err
}
