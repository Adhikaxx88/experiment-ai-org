package api

import (
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"strconv"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
)

func (r *request) id() c.UUID { return c.UUID(r.PathValue("id")) }

func (r *request) reader() evidence.Principal {
	return evidence.Principal{Project: r.Project, Actor: r.Actor}
}

func (s *server) create(w http.ResponseWriter, r *request) error {
	keys := r.Header.Values("Idempotency-Key")
	if len(keys) != 1 || !valid("Key", keys[0]) {
		return invalid
	}
	var exists bool
	if err := s.DB.QueryRowContext(r.Context(), "SELECT EXISTS(SELECT FROM public.projects WHERE id=$1)", r.Project).Scan(&exists); err != nil {
		return err
	}
	if !exists {
		return denied
	}
	id, err := s.CreateRun(r.Context(), store.Principal{Project: r.Project, Actor: r.Actor}, c.Key(keys[0]), "api-v1", r.raw)
	if err != nil {
		return err
	}
	return reply(w, 202, object{"run_id": id})
}

func (s *server) getCase(w http.ResponseWriter, r *request) error {
	k := r.PathValue("case")
	if !valid("Key", k) {
		return invalid
	}
	var id c.UUID
	if err := s.DB.QueryRowContext(r.Context(), "SELECT run_id FROM public.cases WHERE project_id=$1 AND owner_id=$2 AND case_id=$3", r.Project, r.Actor, k).Scan(&id); err != nil {
		return err
	}
	in, err := s.Case(r.Context(), r.Project, id)
	if err != nil {
		return err
	}
	return reply(w, 200, in)
}

func (s *server) access(r *request) error {
	var ok bool
	err := s.DB.QueryRowContext(r.Context(), `SELECT EXISTS(SELECT FROM public.cases cs
 WHERE `+readable+` AND cs.run_id=$4)`, r.Project, r.Role, r.Actor, r.id()).Scan(&ok)
	if err != nil {
		return err
	}
	if !ok {
		return denied
	}
	return nil
}

func (s *server) get(w http.ResponseWriter, r *request) error {
	// Read access and the public projection share one statement snapshot.
	// A missing or inaccessible row returns sql.ErrNoRows, mapped to 403.
	// Never expose legacy result blobs, error text, file paths or evaluator inputs.
	var raw []byte
	err := s.DB.QueryRowContext(r.Context(), `SELECT jsonb_build_object(
 'schema_version','1.0','run_id',r.id,'project_id',r.project_id,'case_id',cs.case_id,
 'state_version',cs.state_version,'config_version',cs.config_version,'limits',cs.payload->'limits',
 'status',CASE WHEN r.status='succeeded' THEN 'COMPLETED' ELSE upper(r.status) END,
 'result', CASE WHEN r.result IS NOT NULL THEN jsonb_build_object('summary',r.result->>'public_summary') END,
 'usage',jsonb_build_object('input_tokens',r.total_input_tokens,'output_tokens',r.total_output_tokens,'cost_usd',r.total_cost_usd),
 'benchmark',CASE WHEN b.run_id IS NOT NULL THEN jsonb_build_object('suite',b.suite,'dataset_version',b.dataset_version) END,
 'approvals',ARRAY(SELECT action_id FROM public.approvals WHERE run_id=r.id AND status='HOLD' AND expires_at>now() AND r.status='waiting_approval'),
 'artifacts',ARRAY(SELECT artifact_id FROM public.evidence_refs WHERE run_id=r.id AND retention_until>now()))
 FROM public.runs r JOIN public.cases cs ON cs.run_id=r.id AND cs.project_id=r.project_id
 LEFT JOIN public.benchmark_runs b ON b.run_id=r.id AND b.project_id=r.project_id
 WHERE `+readable+` AND r.id=$4 AND (NOT $5::boolean OR b.run_id IS NOT NULL)`,
		r.Project, r.Role, r.Actor, r.id(), r.Pattern == "GET /api/v1/benchmarks/{id}").Scan(&raw)
	if err != nil {
		return err
	}
	return reply(w, 200, json.RawMessage(raw))
}

func (s *server) artifact(w http.ResponseWriter, r *request) error {
	if err := s.access(r); err != nil {
		return err
	}
	data, err := s.audit.Artifact(r.Context(), r.reader(), r.id(), c.UUID(r.PathValue("artifact")))
	if err != nil {
		return err
	}
	return reply(w, 200, data)
}

func (s *server) cancel(w http.ResponseWriter, r *request) error {
	if err := s.access(r); err != nil {
		return err
	}
	run, err := s.Run(r.Context(), r.Project, r.id())
	if err != nil {
		return err
	}
	if run.Status != c.RunStatusStopping && run.Status != c.RunStatusCancelled {
		if err = s.Transition(r.Context(), r.Project, r.id(), run.StateVersion, c.RunStatusStopping); err != nil {
			return err
		}
		run.Status = c.RunStatusStopping
	}
	return reply(w, 202, object{"status": run.Status})
}

// Audit IDs are DB sequence numbers. Current-state frames never advance
// the cursor: cancelling a run does not fabricate an audit event.
func (s *server) events(w http.ResponseWriter, r *request) error {
	var cursor, version int64
	if h := r.Header.Values("Last-Event-ID"); len(h) > 0 {
		n, err := strconv.ParseInt(h[0], 10, 64)
		if len(h) != 1 || err != nil || n < 0 || h[0] != strconv.FormatInt(n, 10) {
			return invalid
		}
		cursor = n
	}
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	for {
		if !s.active(r) {
			if version == 0 {
				return unauthorized
			}
			return nil
		}
		err := s.access(r)
		var audit evidence.Audit
		var run c.Run
		if err == nil {
			audit, err = s.audit.Snapshot(r.Context(), r.reader(), r.id())
		}
		if err == nil {
			run, err = s.Run(r.Context(), r.Project, r.id())
		}
		if err != nil {
			if version != 0 {
				return nil
			}
			return err
		}
		if cursor > int64(len(audit.Events)) && version != 0 {
			return nil
		}
		if version == 0 {
			if cursor > int64(len(audit.Events)) {
				return conflict
			}
			w.Header().Set("Content-Type", "text/event-stream")
			w.Header().Set("X-Accel-Buffering", "no")
		}
		for _, event := range audit.Events[cursor:] {
			data, _ := json.Marshal(event)
			if _, err = fmt.Fprintf(w, "id: %d\nevent: %s\ndata: %s\n\n", event.Seq, event.Kind, data); err != nil {
				return nil
			}
			cursor = event.Seq
		}
		if version != run.StateVersion {
			data, _ := json.Marshal(run)
			if _, err = fmt.Fprintf(w, "event: run.status\ndata: %s\n\n", data); err != nil {
				return nil
			}
			version = run.StateVersion
		}
		if r.flush() != nil {
			return nil
		}
		select {
		case <-r.Context().Done():
			return nil
		case <-ticker.C:
		}
	}
}

// A claim fences stale holders by generation. Never consume action or
// decision messages. Restarted workers may recover an expired RUNNING lease.
func (s *server) claim(w http.ResponseWriter, r *request) error {
	ctx := r.Context()
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var id c.UUID
	var raw []byte
	var status string
	err = tx.QueryRowContext(ctx, `SELECT r.id,cs.payload,r.status FROM public.runs r
 JOIN public.cases cs ON cs.run_id=r.id AND cs.project_id=r.project_id
 JOIN public.outbox o ON o.run_id=r.id AND o.kind='run.created'
 LEFT JOIN public.run_leases l ON l.run_id=r.id
 WHERE r.project_id=$1 AND ((r.status='queued' AND o.delivered_at IS NULL AND o.available_at<=now()
 AND (o.lease_until IS NULL OR o.lease_until<=now()))
 OR ((r.status='running' OR ($2 AND r.status IN ('waiting_approval','stopping'))) AND (l.expires_at<=now() OR ($2 AND l.run_id IS NULL AND r.status='stopping'))))
 ORDER BY r.created_at,r.id LIMIT 1 FOR UPDATE OF r,cs,o SKIP LOCKED`, r.Project, r.Actor == "offline-worker" && string(r.Project) == os.Getenv("NUSA_OFFLINE_PROJECT")).Scan(&id, &raw, &status)
	if errors.Is(err, sql.ErrNoRows) {
		return conflict
	}
	if err != nil {
		return err
	}
	in, err := c.Decode[c.Case](raw)
	if err != nil {
		return err
	}
	var gen int64
	var until time.Time
	err = tx.QueryRowContext(ctx, `INSERT INTO public.run_leases(project_id,run_id,holder,generation,expires_at)
 VALUES($1,$2,$3,1,clock_timestamp()+interval '30 seconds')
 ON CONFLICT(run_id) DO UPDATE SET holder=$3,generation=run_leases.generation+1,expires_at=excluded.expires_at
 WHERE run_leases.expires_at<=clock_timestamp() RETURNING generation,expires_at`, r.Project, id, r.Actor).Scan(&gen, &until)
	if errors.Is(err, sql.ErrNoRows) {
		return conflict
	}
	if err != nil {
		return err
	}
	if status == "queued" {
		if err = setState(r, tx, id, "running"); err != nil {
			return err
		}
		_, err = tx.ExecContext(ctx, `UPDATE public.outbox SET delivered_at=now(),lease_token=NULL,lease_until=NULL,attempts=attempts+1
 WHERE run_id=$1 AND kind='run.created'`, id)
		if err != nil {
			return err
		}
	}
	if err = tx.Commit(); err != nil {
		return err
	}
	return reply(w, 200, object{"run_id": id, "case": in, "generation": gen, "expires_at": until})
}

// Only called with both parent rows locked, inside the claim/approval transaction.
func setState(r *request, tx *sql.Tx, id c.UUID, state string) error {
	_, err := tx.ExecContext(r.Context(), `UPDATE public.runs SET status=$3::text,
 started_at=coalesce(started_at,now()),finished_at=CASE WHEN $3='failed' THEN now() ELSE finished_at END
 WHERE project_id=$1 AND id=$2`, r.Project, id, state)
	if err != nil {
		return err
	}
	_, err = tx.ExecContext(r.Context(), "UPDATE public.cases SET state_version=state_version+1 WHERE run_id=$1", id)
	return err
}
