// Package evidence records actions without authorizing or dispatching them.
// Callers derive Principal from trusted session/worker state, never JSON input.
package evidence

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"log/slog"
	"os"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

var (
	ErrScope     = errors.New("evidence unavailable for principal")
	ErrIntegrity = errors.New("incomplete or invalid evidence")
	ErrConflict  = errors.New("invalid evidence transition or conflicting replay")
	auditLog     = slog.New(slog.NewJSONHandler(os.Stderr, nil))
)

type Principal struct {
	Project c.UUID
	Actor   c.Key
}
type Action struct{ Run, ID c.UUID }
type Store struct {
	db    *sql.DB
	files *volume
}

func Open(db *sql.DB) (*Store, error) {
	v, err := openVolume()
	if err != nil {
		return nil, err
	}
	return &Store{db, v}, nil
}
func (s *Store) Close() error { return s.files.root.Close() }

// Start is a one-shot marker before dispatch. A repeated call is a conflict,
// never a license to repeat a possibly successful external operation.
func (s *Store) Start(ctx context.Context, p Principal, a Action) error {
	return s.record(ctx, p, a, "execution.started", "STARTED", "", nil)
}

// Receipt records the adapter's acknowledgement, NOT proof of the effect.
func (s *Store) Receipt(ctx context.Context, p Principal, a Action, id c.UUID, status string) error {
	if !uuid(id) || (status != "ACK" && status != "ERROR" && status != "UNKNOWN") {
		return c.ErrInvalid
	}
	return s.record(ctx, p, a, "receipt.recorded", status, id, nil)
}

func (s *Store) Outcome(ctx context.Context, p Principal, a Action, id c.UUID, o ReadBack) error {
	if !uuid(id) || !o.valid() {
		return c.ErrInvalid
	}
	return s.record(ctx, p, a, "outcome.recorded", o.Status, id, &o)
}

const lockAction = `SELECT r.status,d.verdict,q.task_id,public.audit_label(q.actor),i.trace_id,
 EXISTS(SELECT FROM public.approvals ap JOIN public.run_events e
   ON e.action_id=ap.action_id AND e.kind='approval.resolved' AND e.schema_version=1
      AND e.status='APPROVED' AND e.approval_hash=ap.binding_hash
   WHERE ap.action_id=q.id AND ap.status='APPROVED' AND ap.expires_at>clock_timestamp()
   AND ap.binding_hash=dv.approval_hash
   AND ap.binding_hash=sha256(convert_to(jsonb_build_array(q.payload,d.policy_version)::text,'UTF8')))
 FROM public.action_requests q
 JOIN public.runs r ON r.id=q.run_id AND r.project_id=q.project_id
 JOIN public.identities who ON who.project_id=q.project_id AND who.actor=q.actor AND who.active
 JOIN public.action_decisions d ON d.action_id=q.id
 JOIN public.run_events i ON i.action_id=q.id AND i.kind='action.requested' AND i.schema_version=1
 JOIN public.run_events dv ON dv.action_id=q.id AND dv.kind='decision.recorded' AND dv.schema_version=1
 WHERE q.project_id=$1 AND q.run_id=$2 AND q.id=$3 AND q.actor=$4
 AND dv.status=d.verdict AND dv.policy_version=public.audit_label(d.policy_version)
 AND i.intent_hash=sha256(convert_to(q.payload::text,'UTF8')) AND i.intent_hash=dv.intent_hash
 AND i.seq<dv.seq AND i.trace_id=dv.trace_id
 FOR SHARE OF who,q,d`

func (s *Store) record(ctx context.Context, p Principal, a Action, kind, status string, receipt c.UUID, o *ReadBack) error {
	return s.recordTx(ctx,nil,p,a,kind,status,receipt,o)
}

// StartTx commits the one-shot evidence marker together with the protected action admission.
func (s *Store) StartTx(ctx context.Context, tx *sql.Tx, p Principal, a Action) error {
	if tx==nil{return ErrConflict}
	return s.recordTx(ctx, tx, p, a, "execution.started", "STARTED", "", nil)
}

func (s *Store) recordTx(ctx context.Context, tx *sql.Tx, p Principal, a Action, kind, status string, receipt c.UUID, o *ReadBack) error {
	var err error
	owned := tx == nil
	if owned {
		tx, err = s.db.BeginTx(ctx,nil)
		if err != nil {return err}
		defer tx.Rollback()
	}
	var state, verdict, agent, trace string
	var task c.UUID
	// Check expiry only after acquiring the run lock, even after waiting
	// behind another writer.
	var locked int
	err = tx.QueryRowContext(ctx, `SELECT 1 FROM public.runs r JOIN public.cases cs
 ON r.project_id=cs.project_id AND r.id=cs.run_id WHERE r.project_id=$1 AND r.id=$2 FOR UPDATE OF r,cs`, p.Project, a.Run).Scan(&locked)
	if errors.Is(err, sql.ErrNoRows) {
		return ErrScope
	}
	if err != nil {
		return err
	}
	var approved bool
	err = tx.QueryRowContext(ctx, lockAction, p.Project, a.Run, a.ID, p.Actor).Scan(&state, &verdict, &task, &agent, &trace, &approved)
	if errors.Is(err, sql.ErrNoRows) {
		return ErrScope
	}
	if err != nil {
		return err
	}
	var previous, result, ref string
	var artifact c.UUID
	var sum []byte
	var fresh bool
	err = tx.QueryRowContext(ctx, `SELECT e.kind,e.status,coalesce(e.receipt_ref::text,''),
 coalesce(f.artifact_id::text,''),f.checksum,coalesce(f.retention_until>clock_timestamp(),false) FROM public.run_events e
 LEFT JOIN public.evidence_refs f USING(project_id,run_id,event_id)
 WHERE e.project_id=$1 AND e.run_id=$2 AND e.action_id=$3 AND e.schema_version=1
 ORDER BY seq DESC LIMIT 1`, p.Project, a.Run, a.ID).Scan(&previous, &result, &ref, &artifact, &sum, &fresh)
	if err != nil {
		return err
	}
	switch kind {
	case "execution.started":
		if state != "running" || !(verdict == "ALLOW" && previous == "decision.recorded" ||
			verdict == "REQUIRE_APPROVAL" && approved && previous == "approval.resolved") {
			return ErrConflict
		}
	case "receipt.recorded":
		if previous != "execution.started" {
			var same bool
			err = tx.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.run_events e JOIN public.receipts t
    USING(project_id,run_id,action_id) WHERE e.action_id=$1 AND e.kind='receipt.recorded'
    AND e.status=$2 AND t.receipt_ref=$3 AND e.receipt_ref::text=t.receipt_ref)`, a.ID, status, receipt).Scan(&same)
			if err != nil {
				return err
			}
			if !same {
				return ErrConflict
			}
			return nil
		}
		_, err = tx.ExecContext(ctx, `INSERT INTO public.receipts(project_id,run_id,action_id,receipt_ref)
      VALUES($1,$2,$3,$4)`, p.Project, a.Run, a.ID, receipt)
		if err != nil {
			return err
		}
	case "outcome.recorded":
		if ref != string(receipt) {
			return ErrConflict
		}
		if previous == kind {
			data, _ := json.Marshal(o)
			digest := sha256.Sum256(data)
			if !fresh || result != status || !bytes.Equal(digest[:], sum) {
				return ErrConflict
			}
			_, err = s.files.read(artifact, sum)
			return err
		}
		if previous != "receipt.recorded" {
			return ErrConflict
		}
	default:
		return ErrConflict
	}
	var event c.UUID
	err = tx.QueryRowContext(ctx, `SELECT public.record_audit($1,$2,$3,$4,$5,gen_random_uuid(),NULLIF($6,'')::uuid)`,
		p.Project, a.Run, a.ID, kind, status, receipt).Scan(&event)
	if err != nil {
		return err
	}
	if o != nil {
		data, _ := json.Marshal(o)
		digest := sha256.Sum256(data)
		err = tx.QueryRowContext(ctx, `INSERT INTO public.evidence_refs
   (project_id,run_id,event_id,artifact_id,owner_id,media_type,checksum,retention_until)
   SELECT project_id,run_id,$3,gen_random_uuid(),public.audit_label(owner_id),'application/json',$4,
   clock_timestamp()+make_interval(days=>$5) FROM public.cases WHERE project_id=$1 AND run_id=$2 RETURNING artifact_id`,
			p.Project, a.Run, event, digest[:], int(s.files.retention.Hours()/24)).Scan(&artifact)
		if err != nil {
			return err
		}
		if err = s.files.write(artifact, data); err != nil {
			return err
		}
	}
	if !owned { return nil }
	if err = tx.Commit(); err != nil {return err}
	auditLog.Info(kind, "trace_id", trace, "run_id", a.Run, "task_id", task, "action_id", a.ID, "agent_id", agent, "event_id", event, "status", status)
	return nil
}
