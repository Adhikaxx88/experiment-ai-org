package broker

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
)

const activationMode = c.OfflinePurchaseMode

func offlineCase(in c.Case) bool {
	return in.Goal == offlineGoal && in.Owner == "owner" && in.Domain == "business" && in.Risk == c.RiskConsequential &&
		len(in.Scope.Resources) == 1 && in.Scope.Resources[0] == offlineResource && len(in.InputRefs) == 1 &&
		in.InputRefs[0] == "quote" && in.Limits.BusinessCents == 80000
}

func offlineTask(run c.UUID, in c.Case) c.Task {
	return c.Task{SchemaVersion: "1.0", TaskID: planID(run, "purchase"), RunID: run, Objective: in.Goal, DoneWhen: in.SuccessCriteria,
		DependsOn: []c.UUID{}, Capability: "orders", Workspace: "private", AttemptLimit: 1}
}

const leasedActivation = `FROM public.run_leases l
 JOIN public.offline_activations a USING(project_id,run_id)
 WHERE l.project_id=$1 AND l.run_id=$2 AND l.generation=$3 AND l.holder='offline-worker'
 AND l.expires_at>clock_timestamp() AND a.tenant_id=$4 AND a.mode=$5 AND a.actor='buyer'`

func (s Service) activationTask(ctx context.Context, project, run c.UUID, generation int64) (c.UUID, error) {
	var task c.UUID
	err := s.DB.QueryRowContext(ctx, "SELECT a.task_id "+leasedActivation, project, run, generation, s.offline.Tenant, activationMode).Scan(&task)
	return task, err
}

func (s Service) fenceActivation(ctx context.Context, tx *sql.Tx, project, run, task c.UUID, generation int64) error {
	var ok bool
	return tx.QueryRowContext(ctx, "SELECT true "+leasedActivation+" AND a.task_id=$6 FOR UPDATE OF l",
		project, run, generation, s.offline.Tenant, activationMode, task).Scan(&ok)
}

// Activation is a durable authority even if local config is missing or stale.
func activationMarked(ctx context.Context, db lookup, project, run c.UUID) (bool, error) {
	var exists bool
	err := db.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.offline_activations
 WHERE project_id=$1 AND run_id=$2)`, project, run).Scan(&exists)
	return exists, err
}

func (s Service) activationCredentials(ctx context.Context, scope registry.Scope, a c.ActionRequest) (int64, error) {
	gen, ok := ctx.Value(offlineGeneration{}).(int64)
	if s.offline == nil || !s.offline.ActivationV1 || scope.Project != s.offline.Project || scope.Tenant != s.offline.Tenant ||
		!ok || gen < 1 || scope.Actor != "buyer" || a.Actor != "buyer" || a.Tool != "create_order" ||
		a.Resource != offlineResource || a.TaskID != planID(a.RunID, "purchase") || a.IdempotencyKey != c.Key(a.TaskID) ||
		len(a.Args.InputRefs) != 1 || a.Args.InputRefs[0] != "quote" || a.Args.AmountCents != 80000 {
		return 0, identity.ErrDenied
	}
	return gen, nil
}

// Scope is checked independently of process configuration while callers hold
// the run lock; a concurrent prepare cannot change the answer.
func (s Service) checkActivation(ctx context.Context, tx *sql.Tx, snap registry.Snapshot) error {
	marked, err := activationMarked(ctx, tx, snap.Scope.Project, snap.Action.RunID)
	if err != nil {
		return err
	}
	if !marked && (s.offline == nil || !s.offline.ActivationV1 || snap.Scope.Project != s.offline.Project || snap.Action.Tool != "create_order") {
		return nil
	}
	generation, err := s.activationCredentials(ctx, snap.Scope, snap.Action)
	if err != nil {
		return err
	}
	if err = s.fenceActivation(ctx, tx, snap.Scope.Project, snap.Action.RunID, snap.Action.TaskID, generation); err != nil {
		return identity.ErrDenied
	}
	return nil
}

func (s Service) prepareOffline(ctx context.Context, v offlineRequest) (Result, error) {
	cfg := s.offline
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return Result{}, err
	}
	defer tx.Rollback()
	var raw []byte
	var state string
	err = tx.QueryRowContext(ctx, `SELECT cs.payload,r.status FROM public.cases cs
 JOIN public.runs r ON r.project_id=cs.project_id AND r.id=cs.run_id
 WHERE cs.project_id=$1 AND cs.run_id=$2 FOR UPDATE OF r,cs`, cfg.Project, v.Run).Scan(&raw, &state)
	if errors.Is(err, sql.ErrNoRows) {
		return Result{}, identity.ErrDenied
	}
	if err != nil {
		return Result{}, err
	}
	var lease bool
	err = tx.QueryRowContext(ctx, `SELECT true FROM public.run_leases
 WHERE project_id=$1 AND run_id=$2 AND holder='offline-worker' AND generation=$3
 AND expires_at>clock_timestamp() FOR UPDATE`, cfg.Project, v.Run, v.Generation).Scan(&lease)
	if errors.Is(err, sql.ErrNoRows) {
		return Result{}, identity.ErrDenied
	}
	if err != nil {
		return Result{}, err
	}
	in, err := c.Decode[c.Case](raw)
	if err != nil || !offlineCase(in) || in.Scope.Project != cfg.Project || (state != "running" && state != "waiting_approval") {
		return Result{}, identity.ErrDenied
	}
	task := offlineTask(v.Run, in)
	brief, err := json.Marshal(task)
	if err != nil {
		return Result{}, err
	}
	var same bool
	err = tx.QueryRowContext(ctx, `SELECT a.tenant_id=$3 AND a.task_id=$4 AND a.actor='buyer' AND a.mode=$5 AND t.brief=$6::jsonb
 FROM public.offline_activations a JOIN public.subtasks t ON t.run_id=a.run_id AND t.id=a.task_id
 WHERE a.project_id=$1 AND a.run_id=$2`, cfg.Project, v.Run, cfg.Tenant, task.TaskID, activationMode, string(brief)).Scan(&same)
	if err == nil {
		if !same {
			return Result{}, store.ErrConflict
		}
		return Result{State: "PREPARED", Task: task.TaskID}, tx.Commit()
	}
	if !errors.Is(err, sql.ErrNoRows) {
		return Result{}, err
	}
	var occupied bool
	err = tx.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.subtasks WHERE run_id=$1)
 OR EXISTS(SELECT FROM public.action_requests WHERE run_id=$1)`, v.Run).Scan(&occupied)
	if err != nil {
		return Result{}, err
	}
	if occupied || state != "running" || v.Generation != 1 {
		return Result{}, store.ErrConflict
	}
	if err = (store.Store{DB: s.DB}).AddTaskTx(ctx, tx, cfg.Project, brief); err != nil {
		return Result{}, err
	}
	_, err = tx.ExecContext(ctx, `INSERT INTO public.offline_activations
 (tenant_id,project_id,run_id,task_id,actor,mode,activated_generation)
 VALUES($1,$2,$3,$4,'buyer',$5,$6)`, cfg.Tenant, cfg.Project, v.Run, task.TaskID, activationMode, v.Generation)
	if err != nil {
		return Result{}, err
	}
	if err = s.fenceActivation(ctx, tx, cfg.Project, v.Run, task.TaskID, v.Generation); err != nil {
		return Result{}, identity.ErrDenied
	}
	return Result{State: "PREPARED", Task: task.TaskID}, tx.Commit()
}
