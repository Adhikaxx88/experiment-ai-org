package evidence

import (
	"context"
	"database/sql"
	"errors"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

type Event struct {
	SchemaVersion int       `json:"schema_version"`
	ID            c.UUID    `json:"event_id"`
	Project       c.UUID    `json:"project_id"`
	Run           c.UUID    `json:"run_id"`
	Seq           int64     `json:"seq"`
	At            time.Time `json:"recorded_at"`
	Trace         string    `json:"trace_id"`
	Kind          string    `json:"kind"`
	Status        string    `json:"status"`
	Action        c.UUID    `json:"action_id,omitempty"`
	Task          c.UUID    `json:"task_id,omitempty"`
	Agent         string    `json:"agent_id,omitempty"`
	Tool          string    `json:"tool,omitempty"`
	Resource      string    `json:"resource,omitempty"`
	IntentHash    string    `json:"intent_hash,omitempty"`
	Policy        string    `json:"policy_version,omitempty"`
	ApprovalHash  string    `json:"approval_hash,omitempty"`
	Receipt       c.UUID    `json:"receipt_ref,omitempty"`
	Artifact      c.UUID    `json:"artifact_id,omitempty"`
	Checksum      string    `json:"sha256,omitempty"`
	Actual        *ReadBack `json:"actual,omitempty"`
}

type Audit struct {
	Events   []Event `json:"events"`
	Verified bool    `json:"verified"`
}

const authorized = `cs.project_id=$1 AND cs.run_id=$2 AND
 (cs.owner_id=$3 OR EXISTS(SELECT FROM public.evidence_readers ar
 WHERE ar.project_id=cs.project_id AND ar.actor=$3))`

func (s *Store) Artifact(ctx context.Context, p Principal, run, id c.UUID) (ReadBack, error) {
	var digest []byte
	err := s.db.QueryRowContext(ctx, `SELECT f.checksum FROM public.cases cs JOIN public.evidence_refs f
 USING(project_id,run_id) JOIN public.run_events e USING(project_id,run_id,event_id)
 WHERE `+authorized+` AND f.artifact_id=$4 AND f.retention_until>clock_timestamp()
 AND e.schema_version=1 AND e.kind='outcome.recorded'`, p.Project, run, p.Actor, id).Scan(&digest)
	if errors.Is(err, sql.ErrNoRows) {
		return ReadBack{}, ErrScope
	}
	if err != nil {
		return ReadBack{}, err
	}
	return s.files.read(id, digest)
}

// Snapshot is an internal audit/evaluator API, not a public HTTP route.
// An unfinished chain is visible but cannot be certified as successful.
func (s *Store) Snapshot(ctx context.Context, p Principal, run c.UUID) (Audit, error) {
	tx, err := s.db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true, Isolation: sql.LevelRepeatableRead})
	if err != nil {
		return Audit{}, err
	}
	defer tx.Rollback()
	var ok bool
	err = tx.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.cases cs WHERE `+authorized+`)`, p.Project, run, p.Actor).Scan(&ok)
	if err != nil {
		return Audit{}, err
	}
	if !ok {
		return Audit{}, ErrScope
	}
	return reconstruct(ctx, tx, s.files, p.Project, run)
}

// CheckCompletion runs under the coordinator's existing run lock. Reuse the
// same reconstruction and byte checks, with no external reader capability.
func CheckCompletion(ctx context.Context, tx *sql.Tx, project, run c.UUID) error {
	var hasActions bool
	err := tx.QueryRowContext(ctx, "SELECT EXISTS(SELECT FROM public.action_requests WHERE project_id=$1 AND run_id=$2)", project, run).Scan(&hasActions)
	if err != nil || !hasActions {
		return err
	}
	v, err := openVolume()
	if err != nil {
		return err
	}
	defer v.root.Close()
	a, err := reconstruct(ctx, tx, v, project, run)
	if err != nil {
		return err
	}
	if !a.Verified {
		return ErrIntegrity
	}
	return nil
}

const events = `SELECT e.schema_version,e.event_id,e.seq,e.recorded_at,e.trace_id,e.kind,e.status,
 coalesce(e.action_id::text,''),coalesce(e.task_id::text,''),coalesce(e.agent_id,''),
 coalesce(e.tool,''),coalesce(e.resource,''),coalesce(encode(e.intent_hash,'hex'),''),
 coalesce(e.policy_version,''),coalesce(encode(e.approval_hash,'hex'),''),
 coalesce(e.receipt_ref::text,''),coalesce(f.artifact_id::text,''),coalesce(encode(f.checksum,'hex'),''),
 f.checksum,coalesce(f.retention_until>clock_timestamp(),false),
 coalesce(t.receipt_ref=e.receipt_ref::text,false)
 FROM public.run_events e LEFT JOIN public.evidence_refs f USING(project_id,run_id,event_id)
 LEFT JOIN public.receipts t ON (e.project_id,e.run_id,e.action_id)=(t.project_id,t.run_id,t.action_id)
 WHERE e.project_id=$1 AND e.run_id=$2 AND e.schema_version=1 ORDER BY e.seq`

func reconstruct(ctx context.Context, tx *sql.Tx, v *volume, project, run c.UUID) (Audit, error) {
	var count int
	err := tx.QueryRowContext(ctx, "SELECT count(*) FROM public.action_requests WHERE project_id=$1 AND run_id=$2", project, run).Scan(&count)
	if err != nil {
		return Audit{}, err
	}
	rows, err := tx.QueryContext(ctx, events, project, run)
	if err != nil {
		return Audit{}, err
	}
	defer rows.Close()
	var out Audit
	last := map[c.UUID]Event{}
	for rows.Next() {
		e := Event{Project: project, Run: run}
		var digest []byte
		var fresh, linked bool
		err = rows.Scan(&e.SchemaVersion, &e.ID, &e.Seq, &e.At, &e.Trace, &e.Kind, &e.Status, &e.Action, &e.Task, &e.Agent,
			&e.Tool, &e.Resource, &e.IntentHash, &e.Policy, &e.ApprovalHash, &e.Receipt, &e.Artifact, &e.Checksum, &digest, &fresh, &linked)
		if err != nil {
			return Audit{}, err
		}
		if e.Seq != int64(len(out.Events)+1) {
			return Audit{}, ErrIntegrity
		}
		if e.Seq == 1 {
			if e.Kind != "run.created" {
				return Audit{}, ErrIntegrity
			}
		} else {
			if e.Trace != out.Events[0].Trace || !follows(last[e.Action], e) {
				return Audit{}, ErrIntegrity
			}
			if e.Receipt != "" && !linked {
				return Audit{}, ErrIntegrity
			}
			if e.Kind == "outcome.recorded" {
				if !fresh {
					return Audit{}, ErrIntegrity
				}
				actual, err := v.read(e.Artifact, digest)
				if err != nil || actual.Status != e.Status {
					return Audit{}, ErrIntegrity
				}
				e.Actual = &actual
			}
			last[e.Action] = e
		}
		out.Events = append(out.Events, e)
	}
	if err = rows.Err(); err != nil {
		return Audit{}, err
	}
	out.Verified = len(out.Events) > 0 && len(last) == count && count > 0
	for _, e := range last {
		if e.Actual == nil || e.Status != "VERIFIED" {
			out.Verified = false
		}
	}
	return out, nil
}

func follows(prev, e Event) bool {
	if prev.ID == "" {
		return e.Kind == "action.requested"
	}
	if e.IntentHash != prev.IntentHash || e.Agent != prev.Agent || e.Task != prev.Task ||
		e.Resource != prev.Resource || e.Tool != prev.Tool {
		return false
	}
	if prev.Kind != "action.requested" && (prev.Policy != e.Policy || prev.ApprovalHash != e.ApprovalHash) {
		return false
	}
	switch e.Kind {
	case "decision.recorded":
		return prev.Kind == "action.requested" && (e.Status == "REQUIRE_APPROVAL") == (e.ApprovalHash != "")
	case "approval.resolved":
		return prev.Kind == "decision.recorded" && prev.Status == "REQUIRE_APPROVAL"
	case "execution.started":
		return prev.Kind == "decision.recorded" && prev.Status == "ALLOW" ||
			prev.Kind == "approval.resolved" && prev.Status == "APPROVED"
	case "receipt.recorded":
		return prev.Kind == "execution.started"
	case "outcome.recorded":
		return prev.Kind == "receipt.recorded" && e.Receipt == prev.Receipt
	}
	return false
}
