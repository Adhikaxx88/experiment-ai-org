package api

import (
	"database/sql"
	"errors"
	"net/http"
	"strconv"
)

// A leased scheduler explicitly acknowledges one completed, independently verified product release.
func (s *server) completeReleasedTask(w http.ResponseWriter, r *request) error {
	header := func(k string) string {
		v := r.Header.Values(k)
		if len(v) != 1 {
			return ""
		}
		return v[0]
	}
	generation, err := strconv.ParseInt(header("Lease-Generation"), 10, 64)
	task, receipt := header("Task-ID"), header("Release-Receipt")
	if err != nil || generation < 1 || strconv.FormatInt(generation, 10) != header("Lease-Generation") || !valid("UUID", task) || !valid("UUID", receipt) {
		return invalid
	}
	tx, err := s.DB.BeginTx(r.Context(), &sql.TxOptions{Isolation: sql.LevelSerializable})
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var status string
	err = tx.QueryRowContext(r.Context(), `SELECT t.status FROM public.run_leases l
        JOIN public.runs run ON run.id=l.run_id AND run.project_id=l.project_id AND run.status='running'
        JOIN public.cases cs ON cs.run_id=l.run_id AND cs.project_id=l.project_id
        JOIN public.product_merge_entries e ON e.run_id=l.run_id AND e.project_id=l.project_id
        JOIN public.iam_projects project ON project.project_id=e.project_id AND project.tenant_id=e.tenant_id
        JOIN public.subtasks t ON t.run_id=e.run_id AND t.id=e.task_id
        JOIN public.quality_releases rel ON rel.action_id=e.release_id AND rel.project_id=e.project_id AND rel.run_id=e.run_id
        JOIN public.quality_verdicts v ON v.action_id=rel.verification AND v.outcome='VERIFIED' AND v.sha256=rel.sha256
        JOIN public.action_requests q ON q.id=e.release_id AND q.task_id=t.id
        JOIN public.identities i ON i.project_id=q.project_id AND i.actor=q.actor AND i.active AND i.human_owner=cs.owner_id
        JOIN public.broker_dispatch d ON d.action_id=e.release_id AND d.state='COMPLETED'
        JOIN public.receipts rc ON rc.action_id=d.action_id AND rc.receipt_ref=$7
        WHERE l.project_id=$1 AND l.run_id=$2 AND l.holder=$3 AND l.generation=$4 AND l.expires_at>clock_timestamp()
          AND e.release_id=$5 AND e.task_id=$6 AND t.status IN ('queued','running','succeeded')
          AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id IN(e.release_id,v.action_id,v.candidate))
          AND NOT EXISTS(SELECT FROM public.watchdog_incidents WHERE action_id=e.release_id AND state<>'RECONCILED')
        FOR UPDATE OF t FOR SHARE OF run,l,i,d`, r.Project, r.id(), r.Actor, generation, r.PathValue("action"), task, receipt).Scan(&status)
	if errors.Is(err, sql.ErrNoRows) {
		return conflict
	}
	if err != nil {
		return err
	}
	if status != "succeeded" {
		result, err := tx.ExecContext(r.Context(), `UPDATE public.subtasks SET status='succeeded',finished_at=clock_timestamp()
            WHERE id=$1 AND run_id=$2 AND status=$3 AND EXISTS(SELECT FROM public.run_leases
               WHERE project_id=$4 AND run_id=$2 AND holder=$5 AND generation=$6 AND expires_at>clock_timestamp())`,
			task, r.id(), status, r.Project, r.Actor, generation)
		if err != nil {
			return err
		}
		n, err := result.RowsAffected()
		if err != nil {
			return err
		}
		if n != 1 {
			return conflict
		}
	}
	if err = tx.Commit(); err != nil {
		return err
	}
	return reply(w, 200, object{"task_id": task, "state": "SUCCEEDED", "receipt_id": receipt})
}
