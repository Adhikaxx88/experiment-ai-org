// Package broker is the private admission and dispatch boundary for protected actions.
package broker

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/governance"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/knowledge"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/sandboxrunner"
	"net/http"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
	"github.com/lib/pq"
)

type Service struct {
	offline  *offlineRuntime
	KB       knowledge.Store
	Sandbox  sandboxrunner.Runner
	DB       *sql.DB
	IAM      identity.Service
	Evidence *evidence.Store
	Gateway  *providers.Client
}

type Result struct {
	Task    c.UUID `json:"task_id,omitempty"`
	Action  c.UUID `json:"action_id"`
	State   string `json:"state"`
	Receipt c.UUID `json:"receipt_id,omitempty"`
	Output  string `json:"output,omitempty"`
}

type asset struct {
	id        c.UUID
	operation string
	amount    int64
}

type lookup interface {
	QueryRowContext(context.Context, string, ...any) *sql.Row
}

func input(ctx context.Context, db lookup, project c.UUID, a c.ActionRequest, version int64) (asset, error) {
	refs := make([]string, len(a.Args.InputRefs))
	for i, r := range a.Args.InputRefs {
		refs[i] = string(r)
	}
	var v asset
	err := db.QueryRowContext(ctx, `SELECT id,operation,CASE WHEN operation='crm.native' AND tool='crm.execute_transfer' THEN ((content::jsonb->>'amount')::numeric*100)::bigint ELSE quantity::bigint*unit_cents END FROM public.broker_inputs i
WHERE project_id=$1 AND run_id=$2 AND tool=$3 AND resource=$4 AND refs=$5 AND expires_at>clock_timestamp()
AND EXISTS(SELECT FROM public.broker_adapters a WHERE a.project_id=i.project_id AND a.tool=i.tool AND a.version=$6 AND a.operation=i.operation)`,
		project, a.RunID, a.Tool, a.Resource, pq.Array(refs), version).Scan(&v.id, &v.operation, &v.amount)
	if errors.Is(err, sql.ErrNoRows) {
		return v, identity.ErrDenied
	}
	return v, err
}

func budget(ctx context.Context, db lookup, project, run c.UUID) (int64, error) {
	var remaining int64
	err := db.QueryRowContext(ctx, `SELECT (c.payload#>>'{limits,business_cents}')::bigint-
COALESCE((SELECT sum(d.amount_cents) FROM public.broker_dispatch d WHERE d.project_id=c.project_id AND d.run_id=c.run_id),0)
FROM public.cases c WHERE c.project_id=$1 AND c.run_id=$2`, project, run).Scan(&remaining)
	return remaining, err
}

func (s Service) existing(ctx context.Context, project, id c.UUID) (Result, bool, error) {
	v := Result{Action: id}
	var receipt sql.NullString
	err := s.DB.QueryRowContext(ctx, `SELECT d.state,r.receipt_ref FROM public.broker_dispatch d
LEFT JOIN public.receipts r ON r.action_id=d.action_id WHERE d.project_id=$1 AND d.action_id=$2`, project, id).Scan(&v.State, &receipt)
	if errors.Is(err, sql.ErrNoRows) {
		return v, false, nil
	}
	if err != nil {
		return v, false, err
	}
	if v.State == "STARTED" {
		v.State = "NEEDS_REVIEW"
	}
	if receipt.Valid {
		v.Receipt = c.UUID(receipt.String)
	}
	return v, true, nil
}

func (s Service) evaluate(ctx context.Context, snap registry.Snapshot, in identity.Input) (c.Decision, error) {
	engine := s.IAM.Policy
	active, err := governance.Active(ctx, s.DB, snap.Scope.Project, false)
	if err == nil {
		engine = active.Engine
	} else if !errors.Is(err, sql.ErrNoRows) {
		return c.Decision{}, err
	}
	var digest string
	e := s.DB.QueryRowContext(ctx, `SELECT encode(digest,'hex') FROM public.policy_versions WHERE project_id=$1 AND version=$2`, snap.Scope.Project, engine.Version()).Scan(&digest)
	if e != nil {
		return c.Decision{}, e
	}
	decision, err := identity.Evaluate(engine, snap, in, digest)
	if err != nil {
		return decision, err
	}
	for _, obligation := range decision.Obligations {
		switch obligation {
		case "record_evidence", "verify_receipt", "receipt", "qualified_approval":
		default:
			decision.Verdict = c.VerdictDeny
			decision.Reason = "unsupported_policy_obligation"
			decision.Obligations = []c.Key{"record_evidence"}
			return decision, nil
		}
	}
	return decision, nil
}

func (s Service) Execute(ctx context.Context, assertion identity.Secret, grant c.UUID, versions registry.Versions, raw []byte) (Result, error) {
	var empty Result
	action, err := c.Decode[c.ActionRequest](raw)
	if err != nil {
		return empty, c.ErrInvalid
	}
	claims, err := s.IAM.Principal(ctx, assertion)
	if err != nil {
		return empty, err
	}
	if claims.Subject != action.Actor {
		return empty, identity.ErrDenied
	}

	marked, err := activationMarked(ctx, s.DB, claims.Project, action.RunID)
	if err != nil {
		return empty, err
	}
	if marked {
		if _, err = s.activationCredentials(ctx, registry.Scope{Project: claims.Project, Tenant: claims.Tenant, Actor: claims.Subject}, action); err != nil {
			return empty, err
		}
	}
	st := store.Store{DB: s.DB}
	id, err := st.Request(ctx, store.Principal{Project: claims.Project, Actor: claims.Subject}, raw)
	if err != nil {
		return empty, err
	}
	if existing, ok, err := s.existing(ctx, claims.Project, id); ok || err != nil {
		if err == nil && existing.State == "COMPLETED" {
			existing.Output, err = s.readCompletedOutput(ctx, claims.Project, assertion, grant, versions, action, id)
		}
		return existing, err
	}
	// A pending hold survives a restart. Only its actor can see this minimal state.
	expired, err := s.expire(ctx, claims.Project, action.RunID, id)
	if err != nil {
		return empty, err
	}
	if expired {
		return Result{Action: id, State: "DENY"}, nil
	}
	var waiting bool
	if err = s.DB.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.approvals WHERE action_id=$1 AND status='HOLD' AND expires_at>clock_timestamp())`, id).Scan(&waiting); err != nil {
		return empty, err
	}
	if waiting {
		return Result{Action: id, State: "WAITING_APPROVAL"}, nil
	}
	v, err := input(ctx, s.DB, claims.Project, action, versions.Tool)
	if err != nil {
		return empty, err
	}
	remaining, err := budget(ctx, s.DB, claims.Project, action.RunID)
	if err != nil {
		return empty, err
	}
	in := identity.Input{Request: registry.Request{ActionID: id, GrantID: grant, Versions: versions, QuotedAmountCents: &v.amount}, RemainingBusinessCents: &remaining}
	snap, err := s.IAM.Authorize(ctx, assertion, in)
	if err != nil {
		return empty, err
	}
	decision, err := s.evaluate(ctx, snap, in)
	if err != nil {
		return empty, err
	}
	allowed, err := adapterAuthorized(ctx, s.DB, snap, v)
	if err != nil {
		return empty, err
	}
	if !allowed {
		decision.Verdict = c.VerdictDeny
		decision.Reason = "adapter_scope_denied"
		decision.Obligations = []c.Key{"record_evidence"}
	}
	wire, err := json.Marshal(decision)
	if err != nil {
		return empty, err
	}
	if err = st.Decide(ctx, claims.Project, action.RunID, wire); err != nil {
		return empty, err
	}
	if decision.Verdict == c.VerdictDeny {
		return Result{Action: id, State: "DENY"}, nil
	}
	if decision.Verdict == c.VerdictRequireApproval {
		var status string
		err = s.DB.QueryRowContext(ctx, `SELECT CASE WHEN expires_at<=clock_timestamp() THEN 'EXPIRED' ELSE status END FROM public.approvals WHERE action_id=$1`, id).Scan(&status)
		if err != nil {
			return empty, err
		}
		if status == "HOLD" {
			return Result{Action: id, State: "WAITING_APPROVAL"}, nil
		}
		if status != "APPROVED" {
			return empty, identity.ErrDenied
		}
	}
	modelAction := v.operation == "model.generate" || v.operation == "model.plan" || v.operation == "kb.rag"
	if modelAction && s.Gateway == nil {
		return empty, quota.ErrUnavailable
	}
	var claim *quota.Claim
	ledger := quota.Ledger{DB: s.DB}
	if !modelAction {
		canonical, _ := json.Marshal(action)
		hash := sha256.Sum256(canonical)
		scope := quota.Scope{ProjectID: string(claims.Project), RunID: string(action.RunID), AgentID: string(action.Actor)}
		res, err := ledger.Reserve(ctx, quota.ReserveRequest{Scope: scope, RequestID: string(id), Kind: "tool", Fingerprint: hex.EncodeToString(hash[:])})
		if err != nil {
			return empty, err
		}
		if res.Replayed || res.State != "held" || res.LeaseToken == "" {
			return empty, quota.ErrConflict
		}
		claim = &quota.Claim{Scope: scope, RequestID: string(id), LeaseToken: res.LeaseToken}
	}
	receipt, err := s.admit(ctx, assertion, in, snap, v, claim)
	if err != nil {
		if claim != nil {
			_ = ledger.Release(ctx, *claim)
		}
		return empty, err
	}
	return s.perform(ctx, snap, v, claim, receipt)
}

func (s Service) admit(ctx context.Context, assertion identity.Secret, in identity.Input, snap registry.Snapshot, v asset, claim *quota.Claim) (c.UUID, error) {
	tx, err := s.DB.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
	if err != nil {
		return "", err
	}
	defer tx.Rollback()
	var one int
	err = tx.QueryRowContext(ctx, `SELECT 1 FROM public.runs r JOIN public.cases c ON c.project_id=r.project_id AND c.run_id=r.id
WHERE r.project_id=$1 AND r.id=$2 AND r.status='running' AND NOT EXISTS(SELECT FROM public.watchdog_incidents w JOIN public.broker_dispatch prior USING(action_id) WHERE prior.project_id=r.project_id AND prior.run_id=r.id AND w.state<>'RECONCILED') FOR UPDATE OF r,c`, snap.Scope.Project, snap.Action.RunID).Scan(&one)
	if err != nil {
		return "", err
	}
	if err = s.checkActivation(ctx, tx, snap); err != nil {
		return "", err
	}
	active, activeErr := governance.Active(ctx, tx, snap.Scope.Project, true)
	if activeErr == nil {
		var count int
		err = tx.QueryRowContext(ctx, "SELECT count(*) FROM public.broker_dispatch WHERE project_id=$1 AND run_id=$2 AND state IN('STARTED','NEEDS_REVIEW')", snap.Scope.Project, snap.Action.RunID).Scan(&count)
		if err != nil {
			return "", err
		}
		if count >= active.Parallel {
			return "", quota.ErrExhausted
		}
	} else if !errors.Is(activeErr, sql.ErrNoRows) {
		return "", activeErr
	}
	fresh, err := input(ctx, tx, snap.Scope.Project, snap.Action, snap.Versions.Tool)
	if err != nil || fresh != v {
		return "", identity.ErrDenied
	}
	remaining, err := budget(ctx, tx, snap.Scope.Project, snap.Action.RunID)
	if err != nil {
		return "", err
	}
	if remaining < v.amount {
		return "", identity.ErrDenied
	}
	in.RemainingBusinessCents = &remaining
	var revoked bool
	if err = tx.QueryRowContext(ctx, "SELECT EXISTS(SELECT FROM public.broker_revocations WHERE action_id=$1)", snap.ActionID).Scan(&revoked); err != nil {
		return "", err
	}
	if revoked {
		return "", identity.ErrDenied
	}
	if _, err = s.IAM.CheckDispatch(ctx, tx, assertion, in); err != nil {
		return "", err
	}
	allowed, err := adapterAuthorized(ctx, tx, snap, v)
	if err != nil {
		return "", err
	}
	if !allowed {
		return "", identity.ErrDenied
	}
	if claim != nil {
		if _, err = quota.DispatchTx(ctx, tx, *claim, 120); err != nil {
			return "", err
		}
	}
	p := evidence.Principal{Project: snap.Scope.Project, Actor: snap.Scope.Actor}
	a := evidence.Action{Run: snap.Action.RunID, ID: snap.ActionID}
	if err = s.Evidence.StartTx(ctx, tx, p, a); err != nil {
		return "", err
	}
	var receipt c.UUID
	err = tx.QueryRowContext(ctx, `INSERT INTO public.broker_dispatch(action_id,project_id,run_id,input_id,amount_cents,model_alias,state)
VALUES($1,$2,$3,$4,$5,$6,'STARTED') RETURNING receipt_id`, a.ID, p.Project, a.Run, v.id, v.amount, snap.ModelAlias).Scan(&receipt)
	if err != nil {
		return "", err
	}
	return receipt, tx.Commit()
}

func httpStatus(err error) int {
	switch {
	case errors.Is(err, c.ErrInvalid):
		return http.StatusBadRequest
	case errors.Is(err, identity.ErrDenied), errors.Is(err, registry.ErrDenied), errors.Is(err, store.ErrScope):
		return http.StatusForbidden
	case errors.Is(err, store.ErrConflict), errors.Is(err, evidence.ErrConflict), errors.Is(err, quota.ErrConflict):
		return http.StatusConflict
	case errors.Is(err, quota.ErrExhausted):
		return http.StatusTooManyRequests
	default:
		return http.StatusServiceUnavailable
	}
}

func (s Service) expire(ctx context.Context, project, run, id c.UUID) (bool, error) {
	var due bool
	err := s.DB.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.approvals WHERE action_id=$1 AND status='HOLD' AND expires_at<=clock_timestamp())`, id).Scan(&due)
	if err != nil || !due {
		return false, err
	}
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return false, err
	}
	defer tx.Rollback()
	var state string
	err = tx.QueryRowContext(ctx, `SELECT r.status FROM public.runs r JOIN public.cases c ON c.run_id=r.id AND c.project_id=r.project_id WHERE r.id=$1 AND r.project_id=$2 FOR UPDATE OF r,c`, run, project).Scan(&state)
	if err != nil || state != "waiting_approval" {
		return false, err
	}
	result, err := tx.ExecContext(ctx, `UPDATE public.approvals SET status='EXPIRED' WHERE project_id=$1 AND run_id=$2 AND action_id=$3 AND status='HOLD' AND expires_at<=clock_timestamp()`, project, run, id)
	if err != nil {
		return false, err
	}
	count, err := result.RowsAffected()
	if err != nil || count != 1 {
		return false, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE public.runs SET status='failed',finished_at=clock_timestamp() WHERE id=$1 AND project_id=$2", run, project); err != nil {
		return false, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE public.cases SET state_version=state_version+1 WHERE run_id=$1 AND project_id=$2", run, project); err != nil {
		return false, err
	}
	return true, tx.Commit()
}

func (s Service) readCompletedOutput(ctx context.Context, project c.UUID, assertion identity.Secret, grant c.UUID, versions registry.Versions, action c.ActionRequest, id c.UUID) (string, error) {
	var hasOutput bool
	if err := s.DB.QueryRowContext(ctx, "SELECT EXISTS(SELECT FROM public.planner_outputs WHERE action_id=$1) OR EXISTS(SELECT FROM public.message_acknowledgements WHERE action_id=$1) OR EXISTS(SELECT FROM public.quality_artifacts WHERE action_id=$1) OR EXISTS(SELECT FROM public.quality_verdicts WHERE action_id=$1) OR EXISTS(SELECT FROM public.quality_releases WHERE action_id=$1) OR EXISTS(SELECT FROM public.office_actions WHERE action_id=$1) OR EXISTS(SELECT FROM public.crm_transactions WHERE action_id=$1)", id).Scan(&hasOutput); err != nil || !hasOutput {
		return "", err
	}
	tx, err := s.DB.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
	if err != nil {
		return "", err
	}
	defer tx.Rollback()
	v, err := input(ctx, tx, project, action, versions.Tool)
	if err != nil {
		return "", identity.ErrDenied
	}
	remaining, err := budget(ctx, tx, project, action.RunID)
	if err != nil {
		return "", err
	}
	in := identity.Input{Request: registry.Request{ActionID: id, GrantID: grant, Versions: versions, QuotedAmountCents: &v.amount}, RemainingBusinessCents: &remaining}
	if _, err = s.IAM.CheckDispatch(ctx, tx, assertion, in); err != nil {
		return "", err
	}
	var out string
	query := `SELECT o.plan FROM public.planner_outputs o JOIN public.broker_dispatch d USING(action_id)
 WHERE o.action_id=$1 AND d.project_id=$2 AND d.run_id=$3 AND d.input_id=$4 AND d.state='COMPLETED'
 AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id=o.action_id)`
	if v.operation == "message.ack" {
		query = `SELECT json_build_object('message_id',m.message_id,'sender',m.sender,'receiver',m.receiver,'task_id',m.task_id,'kind',m.kind,'context',m.context_text,'evidence_action',m.evidence_action,'evidence_receipt',(SELECT r.receipt_ref FROM public.receipts r WHERE r.project_id=m.project_id AND r.run_id=m.run_id AND r.action_id=m.evidence_action),'expires_at',m.expires_at)
 FROM public.message_acknowledgements a JOIN public.agent_messages m USING(message_id) JOIN public.broker_dispatch d ON d.action_id=a.action_id JOIN public.action_requests q ON q.id=a.action_id
 JOIN public.communication_members src ON (src.project_id,src.run_id,src.actor)=(m.project_id,m.run_id,m.sender)
 JOIN public.communication_members dst ON (dst.project_id,dst.run_id,dst.actor)=(m.project_id,m.run_id,m.receiver)
 JOIN public.identities si ON (si.project_id,si.actor)=(m.project_id,m.sender) AND si.active
 WHERE a.action_id=$1 AND m.project_id=$2 AND m.run_id=$3 AND d.input_id=$4 AND d.state='COMPLETED' AND q.actor=m.receiver
 AND (src.is_hub OR dst.is_hub) AND m.expires_at>clock_timestamp()
 AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id IN(a.action_id,m.action_id))`
	}
	switch v.operation {
	case "sandbox.quote", "sandbox.format-go", "quality.verify", "quality.release":
		selectOutput := map[string]string{"sandbox.quote": "SELECT action_id,content AS value FROM public.quality_artifacts", "sandbox.format-go": "SELECT action_id,content AS value FROM public.quality_artifacts", "quality.verify": "SELECT action_id,json_build_object('verdict',outcome,'reason',reason,'sha256',sha256,'candidate',candidate)::text AS value FROM public.quality_verdicts", "quality.release": "SELECT action_id,sha256 AS value FROM public.quality_releases"}[v.operation]
		query = "SELECT a.value FROM (" + selectOutput + ") a JOIN public.broker_dispatch d USING(action_id) WHERE a.action_id=$1 AND d.project_id=$2 AND d.run_id=$3 AND d.input_id=$4 AND d.state='COMPLETED' AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id=a.action_id)"
	case "office.native":
		query = "SELECT a.result::text FROM public.office_actions a JOIN public.broker_dispatch d USING(action_id) WHERE a.action_id=$1 AND a.project_id=$2 AND a.run_id=$3 AND d.input_id=$4 AND d.state='COMPLETED' AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id=a.action_id)"
	case "crm.native":
		query = "SELECT c.result::text FROM public.crm_transactions c JOIN public.broker_dispatch d USING(action_id) WHERE c.action_id=$1 AND c.project_id=$2 AND c.run_id=$3 AND d.input_id=$4 AND d.state='COMPLETED' AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id=c.action_id)"
	case "model.plan", "message.ack":
	default:
		return "", identity.ErrDenied
	}
	err = tx.QueryRowContext(ctx, query, id, project, action.RunID, v.id).Scan(&out)
	if err != nil {
		return "", identity.ErrDenied
	}
	return out, tx.Commit()
}

func adapterAuthorized(ctx context.Context, db lookup, snap registry.Snapshot, v asset) (bool, error) {
	if v.operation == "office.native" {
		return officeAuthorized(ctx, db, snap, v)
	}
	if v.operation == "crm.native" {
		return crmAuthorized(ctx, db, snap, v)
	}
	if v.operation == "kb.get" || v.operation == "kb.put" || v.operation == "kb.delete" {
		return knowledge.Authorized(ctx, db, snap, v.operation, v.id)
	}
	if v.operation == "quality.verify" || v.operation == "quality.release" {
		return qualityAuthorized(ctx, db, snap, v)
	}
	return messageAuthorized(ctx, db, snap, v)
}
