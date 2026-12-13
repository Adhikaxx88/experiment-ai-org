package api

import (
	"errors"
	"net/http"
	"slices"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/lib/pq"
)

// Apply the same scope as getRun inside the snapshot query, including revocation.
const readable = `cs.project_id=$1 AND (($2='owner' AND cs.owner_id=$3) OR
 ($2='auditor' AND EXISTS(SELECT FROM public.evidence_readers WHERE project_id=$1 AND actor=$3)))`

func (s *server) recent(w http.ResponseWriter, r *request) error {
	rows, err := s.DB.QueryContext(r.Context(), `SELECT cs.run_id,cs.case_id,
 CASE WHEN r.status='succeeded' THEN 'COMPLETED' ELSE upper(r.status) END
 FROM public.cases cs JOIN public.runs r ON r.id=cs.run_id AND r.project_id=cs.project_id
 WHERE `+readable+` ORDER BY r.created_at DESC,r.id LIMIT 50`, r.Project, r.Role, r.Actor)
	if err != nil {
		return err
	}
	defer rows.Close()
	list := []object{}
	for rows.Next() {
		var id, key, status string
		if err = rows.Scan(&id, &key, &status); err != nil {
			return err
		}
		list = append(list, object{"run_id": id, "case_id": key, "status": status})
	}
	if err = rows.Err(); err != nil {
		return err
	}
	return reply(w, 200, list)
}

func (s *server) tasks(w http.ResponseWriter, r *request) error {
	if err := s.access(r); err != nil {
		return err
	}
	rows, err := s.DB.QueryContext(r.Context(), `SELECT t.id,t.brief,upper(t.status),
 ARRAY(SELECT d.depends_on_subtask_id FROM public.subtask_dependencies d
 WHERE d.run_id=t.run_id AND d.subtask_id=t.id ORDER BY d.depends_on_subtask_id)
 FROM public.cases cs JOIN public.subtasks t ON t.run_id=cs.run_id
 WHERE `+readable+` AND cs.run_id=$4 ORDER BY t.created_at,t.id`, r.Project, r.Role, r.Actor, r.id())
	if err != nil {
		return err
	}
	defer rows.Close()
	list := []object{}
	for rows.Next() {
		var raw []byte
		var id c.UUID
		var status string
		var deps []string
		if err = rows.Scan(&id, &raw, &status, pq.Array(&deps)); err != nil {
			return err
		}
		// Never disclose legacy briefs, results or unvalidated dependency identifiers.
		task, err := c.Decode[c.Task](raw)
		if err != nil || task.RunID != r.id() || task.TaskID != id || !matching(task.DependsOn, deps) {
			return errors.New("inconsistent task snapshot")
		}
		list = append(list, object{"task": task, "status": status})
	}
	if err = rows.Err(); err != nil {
		return err
	}
	return reply(w, 200, list)
}

func matching(ids []c.UUID, sorted []string) bool {
	values := make([]string, len(ids))
	for i, id := range ids {
		values[i] = string(id)
	}
	slices.Sort(values)
	return slices.Equal(values, sorted)
}
