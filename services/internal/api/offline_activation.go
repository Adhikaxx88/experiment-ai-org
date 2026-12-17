package api

import (
	"database/sql"
	"errors"
	"net/http"
	"os"
	"strconv"
)

func (s *server) offlineActivation(w http.ResponseWriter, r *request) error {
	w.Header().Set("Cache-Control", "no-store")
	values := r.Header.Values("Lease-Generation")
	if len(values) != 1 {
		return invalid
	}
	generation, err := strconv.ParseInt(values[0], 10, 64)
	if err != nil || generation < 1 || strconv.FormatInt(generation, 10) != values[0] {
		return invalid
	}
	if r.Actor != "offline-worker" || string(r.Project) != os.Getenv("NUSA_OFFLINE_PROJECT") {
		return denied
	}
	var task string
	err = s.DB.QueryRowContext(r.Context(), `SELECT COALESCE(a.task_id::text,'')
 FROM public.run_leases l
 LEFT JOIN public.offline_activations a ON a.project_id=l.project_id AND a.run_id=l.run_id
 AND a.mode='offline-purchase-v1' AND a.actor='buyer'
 WHERE l.project_id=$1 AND l.run_id=$2 AND l.holder=$3 AND l.generation=$4 AND l.expires_at>clock_timestamp()`,
		r.Project, r.id(), r.Actor, generation).Scan(&task)
	if errors.Is(err, sql.ErrNoRows) {
		return denied
	}
	if err != nil {
		return err
	}
	response := object{"run_id": r.id(), "state": "NOT_PREPARED"}
	if task != "" {
		response["state"] = "PREPARED"
		response["task_id"] = task
	}
	return reply(w, http.StatusOK, response)
}
