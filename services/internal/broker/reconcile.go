package broker

import (
	"context"
	"database/sql"
	"errors"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

var ErrUncertain = errors.New("outcome still needs review")

// Reconcile is operator-only. It reads independently persisted state and never submits a job or creates an order.
func (s Service) Reconcile(ctx context.Context, project, run, id c.UUID) (Result, error) {
	p := evidence.Principal{Project: project}
	a := evidence.Action{Run: run, ID: id}
	var operation, state, model string
	var external sql.NullString
	var input, receipt c.UUID
	err := s.DB.QueryRowContext(ctx, `SELECT q.actor,i.operation,d.input_id,d.receipt_id,d.external_ref,d.model_alias,d.state
FROM public.broker_dispatch d JOIN public.broker_inputs i ON i.id=d.input_id JOIN public.action_requests q ON q.id=d.action_id
WHERE d.project_id=$1 AND d.run_id=$2 AND d.action_id=$3`, project, run, id).Scan(&p.Actor, &operation, &input, &receipt, &external, &model, &state)
	if err != nil {
		return Result{}, err
	}
	if state == "COMPLETED" {
		if _, err = s.DB.ExecContext(ctx, "UPDATE public.watchdog_incidents SET state='RECONCILED' WHERE action_id=$1 AND EXISTS(SELECT FROM public.receipts WHERE action_id=$1)", id); err != nil {
			return Result{}, err
		}
		return Result{Action: id, Receipt: receipt, State: state}, nil
	}
	var obs observation
	var claim *quota.Claim
	switch operation {
	case "order.create":
		obs, err = s.readOrder(ctx, id, input)
		if err != nil {
			return Result{Action: id, State: "NEEDS_REVIEW"}, ErrUncertain
		}
		claim = &quota.Claim{Scope: quota.Scope{ProjectID: string(project), RunID: string(run), AgentID: string(p.Actor)}, RequestID: string(id)}
		err = s.DB.QueryRowContext(ctx, `SELECT lease_token::text FROM gateway_t09.call_quota_reservations WHERE project_id=$1 AND run_id=$2 AND agent_id=$3 AND request_id=$4 AND kind='tool'`, project, run, p.Actor, string(id)).Scan(&claim.LeaseToken)
		if err != nil {
			return Result{}, err
		}
	case "model.generate", "model.plan", "kb.rag":
		if s.Gateway == nil || !external.Valid {
			return Result{}, ErrUncertain
		}
		j, err := s.Gateway.Get(ctx, external.String)
		if err != nil || j.Status != "completed" || j.RequestID != string(id) || j.RunID != string(run) || j.Model != model || j.Output == nil {
			return Result{}, ErrUncertain
		}
		if operation == "model.plan" {
			if err := s.registerPlan(ctx, project, run, id, j.Output.OutputText); err != nil {
				return Result{}, ErrUncertain
			}
		}
		obs.readback = evidence.ReadBack{Status: "VERIFIED", Source: "read_back", RecordID: id}
	default:
		return Result{}, ErrUncertain
	}
	result, err := s.finish(ctx, p, a, receipt, claim, obs)
	if err == nil {
		_, err = s.DB.ExecContext(ctx, "UPDATE public.watchdog_incidents SET state='RECONCILED' WHERE action_id=$1", id)
	}
	return result, err
}
