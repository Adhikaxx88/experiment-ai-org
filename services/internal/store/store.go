// Package store owns T02 persistence. Callers supply an authenticated project
// and actor. Nothing in this package dispatches work or grants permission.
package store

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"slices"
	"strings"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/telemetry"
	_ "github.com/lib/pq"
)

type Store struct{ DB *sql.DB }
type Principal struct {
	Project c.UUID
	Actor   c.Key
}

var (
	ErrConflict = errors.New("request conflicts with persisted state")
	ErrScope    = errors.New("outside request scope")
)

func transaction[T any](ctx context.Context, s Store, fn func(*sql.Tx) (T, error)) (T, error) {
	var zero T
	tx, err := s.DB.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelReadCommitted})
	if err != nil {
		return zero, err
	}
	defer tx.Rollback()
	result, err := fn(tx)
	if err != nil {
		return zero, err
	}
	if err = tx.Commit(); err != nil {
		return zero, err
	}
	return result, nil
}

func key(k c.Key) bool {
	b, _ := json.Marshal(k)
	return c.Validate("Key", b) == nil
}

// CreateRun reserves a key using a unique index. A competing insert waits for
// commit/rollback, then a new READ COMMITTED statement sees the winning row.
func (s Store) CreateRun(ctx context.Context, p Principal, requestKey, config c.Key, raw []byte) (c.UUID, error) {
	in, err := c.Decode[c.Case](raw)
	if err != nil || !key(requestKey) || !key(config) {
		return "", c.ErrInvalid
	}
	if in.Scope.Project != p.Project || in.Owner != p.Actor {
		return "", ErrScope
	}
	body, _ := json.Marshal(in)
	return transaction(ctx, s, func(tx *sql.Tx) (c.UUID, error) {
		var id c.UUID
		err := tx.QueryRowContext(ctx, `INSERT INTO public.cases(project_id,case_id,run_id,owner_id,request_key,config_version,payload)
      VALUES($1,$2,gen_random_uuid(),$3,$4,$5,$6) ON CONFLICT DO NOTHING RETURNING run_id`,
			p.Project, in.CaseID, p.Actor, requestKey, config, string(body)).Scan(&id)
		if errors.Is(err, sql.ErrNoRows) {
			err = tx.QueryRowContext(ctx, `SELECT run_id FROM public.cases WHERE project_id=$1 AND owner_id=$2
         AND request_key=$3 AND config_version=$4 AND payload=$5::jsonb`, p.Project, p.Actor, requestKey, config, string(body)).Scan(&id)
			if errors.Is(err, sql.ErrNoRows) {
				return "", ErrConflict
			}
			return id, err
		}
		if err != nil {
			return "", err
		}
		if _, err = tx.ExecContext(ctx, "INSERT INTO public.runs(id,project_id,goal) VALUES($1,$2,$3)", id, p.Project, in.Goal); err != nil {
			return "", err
		}
		if trace := telemetry.ID(ctx); trace != "" {
			if _, err = tx.ExecContext(ctx, "SELECT set_config('nusa.trace_id',$1,true)", trace); err != nil {
				return "", err
			}
		}
		_, err = tx.ExecContext(ctx, "INSERT INTO public.outbox(project_id,run_id,kind) VALUES($1,$2,'run.created')", p.Project, id)
		return id, err
	})
}

const runQuery = `SELECT r.status,c.case_id,c.config_version,c.state_version,c.payload
 FROM public.runs r JOIN public.cases c ON (r.project_id,r.id)=(c.project_id,c.run_id)
 WHERE r.project_id=$1 AND r.id=$2`

type querier interface {
	QueryRowContext(context.Context, string, ...any) *sql.Row
}

func snapshot(ctx context.Context, q querier, project, id c.UUID, lock bool) (c.Run, c.Case, error) {
	var r c.Run
	var status string
	var raw []byte
	stmt := runQuery
	if lock {
		stmt += " FOR UPDATE OF r,c"
	}
	err := q.QueryRowContext(ctx, stmt, project, id).Scan(&status, &r.CaseID, &r.ConfigVersion, &r.StateVersion, &raw)
	if err != nil {
		return r, c.Case{}, err
	}
	in, err := c.Decode[c.Case](raw)
	r.RunID, r.ProjectID, r.SchemaVersion, r.Limits = id, project, in.SchemaVersion, in.Limits
	r.Status = c.RunStatus(strings.ToUpper(status))
	if status == "succeeded" {
		r.Status = c.RunStatusCompleted
	}
	return r, in, err
}

func (s Store) Run(ctx context.Context, project, id c.UUID) (c.Run, error) {
	r, _, err := snapshot(ctx, s.DB, project, id, false)
	return r, err
}

var allowed = map[c.RunStatus][]c.RunStatus{
	"QUEUED":           {"RUNNING", "STOPPING"},
	"RUNNING":          {"WAITING_APPROVAL", "STOPPING", "NEEDS_REVIEW", "COMPLETED", "FAILED"},
	"WAITING_APPROVAL": {"RUNNING", "FAILED", "STOPPING"},
	"STOPPING":         {"CANCELLED", "NEEDS_REVIEW"},
	"NEEDS_REVIEW":     {"RUNNING"},
}

func move(ctx context.Context, tx *sql.Tx, r c.Run, next c.RunStatus) error {
	if !slices.Contains(allowed[r.Status], next) {
		return ErrConflict
	}
	status := strings.ToLower(string(next))
	if next == c.RunStatusCompleted {
		status = "succeeded"
	}
	_, err := tx.ExecContext(ctx, `UPDATE public.runs SET status=$1::text,
 started_at=CASE WHEN $1='running' THEN COALESCE(started_at,now()) ELSE started_at END,
 finished_at=CASE WHEN $1 IN ('failed','cancelled','succeeded') THEN now() ELSE finished_at END
 WHERE id=$2 AND project_id=$3`, status, r.RunID, r.ProjectID)
	if err != nil {
		return err
	}
	_, err = tx.ExecContext(ctx, "UPDATE public.cases SET state_version=state_version+1 WHERE run_id=$1", r.RunID)
	return err
}

// Transition records a trusted coordinator's result. Only Decide may open a HOLD.
func (s Store) Transition(ctx context.Context, project, id c.UUID, version int64, next c.RunStatus) error {
	return s.transition(ctx, project, id, version, next, "", 0)
}

// TransitionLease requires the same live run generation inside the state transaction.
func (s Store) TransitionLease(ctx context.Context, project, id c.UUID, version int64, next c.RunStatus, holder c.Key, generation int64) error {
	if holder == "" || generation < 1 {
		return ErrScope
	}
	return s.transition(ctx, project, id, version, next, holder, generation)
}

func (s Store) transition(ctx context.Context, project, id c.UUID, version int64, next c.RunStatus, holder c.Key, generation int64) error {
	_, err := transaction(ctx, s, func(tx *sql.Tx) (bool, error) {
		r, _, err := snapshot(ctx, tx, project, id, true)
		if err != nil {
			return false, err
		}
		if holder != "" {
			var active bool
			if e := tx.QueryRowContext(ctx, "SELECT true FROM public.run_leases WHERE project_id=$1 AND run_id=$2 AND holder=$3 AND generation=$4 AND expires_at>clock_timestamp() FOR UPDATE", project, id, holder, generation).Scan(&active); e != nil {
				return false, ErrConflict
			}
		}
		if version != r.StateVersion || next == c.RunStatusWaitingApproval {
			return false, ErrConflict
		}
		if next == c.RunStatusRunning || next == c.RunStatusCompleted {
			var blocked bool
			err = tx.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.approvals WHERE run_id=$1
         AND (status<>'APPROVED' OR expires_at<=now()))`, id).Scan(&blocked)
			if err != nil {
				return false, err
			}
			if blocked {
				return false, ErrConflict
			}
		}
		if next == c.RunStatusCompleted {
			if err = evidence.CheckCompletion(ctx, tx, project, id); err != nil {
				return false, err
			}
		}
		return true, move(ctx, tx, r, next)
	})
	return err
}

// Tasks are immutable and may reference only previously inserted tasks in the
// same run. This makes a cycle impossible through this interface.
func (s Store) AddTask(ctx context.Context, project c.UUID, raw []byte) error {
	_, err := transaction(ctx, s, func(tx *sql.Tx) (bool, error) {
		return true, s.AddTaskTx(ctx, tx, project, raw)
	})
	return err
}

// AddTaskTx writes a scoped task under the caller's transaction without committing.
func (s Store) AddTaskTx(ctx context.Context, tx *sql.Tx, project c.UUID, raw []byte) error {
	if tx == nil {
		return ErrConflict
	}
	t, err := c.Decode[c.Task](raw)
	if err != nil {
		return err
	}
	body, _ := json.Marshal(t)
	r, _, err := snapshot(ctx, tx, project, t.RunID, true)
	if err != nil {
		return err
	}
	var same bool
	err = tx.QueryRowContext(ctx, "SELECT brief=$1::jsonb FROM public.subtasks WHERE run_id=$2 AND id=$3", string(body), t.RunID, t.TaskID).Scan(&same)
	if err == nil && same {
		return nil
	}
	if err != nil && !errors.Is(err, sql.ErrNoRows) {
		return err
	}
	if err == nil || r.Status != c.RunStatusRunning {
		return ErrConflict
	}
	_, err = tx.ExecContext(ctx, "INSERT INTO public.subtasks(id,run_id,brief) VALUES($1,$2,$3)", t.TaskID, t.RunID, string(body))
	if err != nil {
		return err
	}
	for _, dep := range t.DependsOn {
		_, err = tx.ExecContext(ctx, "INSERT INTO public.subtask_dependencies(run_id,subtask_id,depends_on_subtask_id) VALUES($1,$2,$3)", t.RunID, t.TaskID, dep)
		if err != nil {
			return err
		}
	}
	return nil
}

func (s Store) Request(ctx context.Context, p Principal, raw []byte) (c.UUID, error) {
	a, err := c.Decode[c.ActionRequest](raw)
	if err != nil {
		return "", err
	}
	if a.Actor != p.Actor {
		return "", ErrScope
	}
	body, _ := json.Marshal(a)
	return transaction(ctx, s, func(tx *sql.Tx) (c.UUID, error) {
		r, in, err := snapshot(ctx, tx, p.Project, a.RunID, true)
		if err != nil {
			return "", err
		}
		var active bool
		err = tx.QueryRowContext(ctx, "SELECT active FROM public.identities WHERE project_id=$1 AND actor=$2 FOR SHARE", p.Project, p.Actor).Scan(&active)
		if err != nil {
			return "", err
		}
		if !active || !slices.Contains(in.Scope.Resources, a.Resource) {
			return "", ErrScope
		}
		var id c.UUID
		var same bool
		err = tx.QueryRowContext(ctx, "SELECT id,payload=$1::jsonb FROM public.action_requests WHERE run_id=$2 AND request_key=$3", string(body), a.RunID, a.IdempotencyKey).Scan(&id, &same)
		if err == nil && same {
			return id, nil
		}
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			return "", err
		}
		if err == nil || r.Status != c.RunStatusRunning {
			return "", ErrConflict
		}
		err = tx.QueryRowContext(ctx, `INSERT INTO public.action_requests(project_id,run_id,task_id,actor,request_key,payload)
      VALUES($1,$2,$3,$4,$5,$6) RETURNING id`, p.Project, a.RunID, a.TaskID, p.Actor, a.IdempotencyKey, string(body)).Scan(&id)
		if err != nil {
			return "", err
		}
		_, err = tx.ExecContext(ctx, "INSERT INTO public.outbox(project_id,run_id,action_id,kind) VALUES($1,$2,$3,'action.requested')", p.Project, a.RunID, id)
		return id, err
	})
}

// Decide persists a policy result, never a tool call. A HOLD binds the full
// immutable request (including actor/resource/args) and policy version.
func (s Store) Decide(ctx context.Context, project, run c.UUID, raw []byte) error {
	d, err := c.Decode[c.Decision](raw)
	if err != nil {
		return err
	}
	body, _ := json.Marshal(d)
	_, err = transaction(ctx, s, func(tx *sql.Tx) (bool, error) {
		r, _, err := snapshot(ctx, tx, project, run, true)
		if err != nil {
			return false, err
		}
		var same bool
		err = tx.QueryRowContext(ctx, "SELECT payload=$1::jsonb FROM public.action_decisions WHERE project_id=$2 AND run_id=$3 AND action_id=$4", string(body), project, run, d.ActionID).Scan(&same)
		if err == nil && same {
			return true, nil
		}
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			return false, err
		}
		if err == nil || r.Status != c.RunStatusRunning {
			return false, ErrConflict
		}
		_, err = tx.ExecContext(ctx, `INSERT INTO public.action_decisions(project_id,run_id,action_id,policy_version,verdict,payload)
       VALUES($1,$2,$3,$4,$5,$6)`, project, run, d.ActionID, d.PolicyVersion, d.Verdict, string(body))
		if err != nil {
			return false, err
		}
		if d.Verdict == c.VerdictRequireApproval {
			_, err = tx.ExecContext(ctx, `INSERT INTO public.approvals(project_id,run_id,action_id,binding_hash,expires_at)
          SELECT project_id,run_id,id,sha256(convert_to(jsonb_build_array(payload,$2::text)::text,'UTF8')),now()+interval '15 minutes'
          FROM public.action_requests WHERE id=$1`, d.ActionID, d.PolicyVersion)
			if err != nil {
				return false, err
			}
			if err = move(ctx, tx, r, c.RunStatusWaitingApproval); err != nil {
				return false, err
			}
		}
		_, err = tx.ExecContext(ctx, "INSERT INTO public.outbox(project_id,run_id,action_id,kind) VALUES($1,$2,$3,'decision.recorded')", project, run, d.ActionID)
		return true, err
	})
	return err
}

// Load typed records only through the project/run pair. Legacy rows have no
// corresponding case and must continue to use their compatibility readers.
func readRecord[T c.Record](row *sql.Row) (T, error) {
	var body []byte
	if err := row.Scan(&body); err != nil {
		var zero T
		return zero, err
	}
	return c.Decode[T](body)
}

func (s Store) Case(ctx context.Context, project, run c.UUID) (c.Case, error) {
	return readRecord[c.Case](s.DB.QueryRowContext(ctx,
		"SELECT payload FROM public.cases WHERE project_id=$1 AND run_id=$2", project, run))
}

func (s Store) Task(ctx context.Context, project, run, task c.UUID) (c.Task, error) {
	return readRecord[c.Task](s.DB.QueryRowContext(ctx, `SELECT t.brief FROM public.subtasks t
 JOIN public.cases c ON t.run_id=c.run_id WHERE c.project_id=$1 AND t.run_id=$2 AND t.id=$3`, project, run, task))
}

func (s Store) Action(ctx context.Context, project, run, id c.UUID) (c.ActionRequest, error) {
	return readRecord[c.ActionRequest](s.DB.QueryRowContext(ctx,
		"SELECT payload FROM public.action_requests WHERE project_id=$1 AND run_id=$2 AND id=$3", project, run, id))
}

func (s Store) Decision(ctx context.Context, project, run, id c.UUID) (c.Decision, error) {
	return readRecord[c.Decision](s.DB.QueryRowContext(ctx,
		"SELECT payload FROM public.action_decisions WHERE project_id=$1 AND run_id=$2 AND action_id=$3", project, run, id))
}
