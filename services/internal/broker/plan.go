package broker

import (
	"context"
	"crypto/sha1"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"strings"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

var planKey = regexp.MustCompile("^[a-z][a-z0-9_.-]{0,63}$")

// UUIDv5 names each assignment identically in the Go Broker and Python scheduler.
func planID(run c.UUID, key string) c.UUID {
	namespace, _ := hex.DecodeString(strings.ReplaceAll(string(run), "-", ""))
	sum := sha1.Sum(append(namespace, []byte(key)...))
	sum[6] = sum[6]&15 | 0x50
	sum[8] = sum[8]&63 | 0x80
	return c.UUID(fmt.Sprintf("%x-%x-%x-%x-%x", sum[:4], sum[4:6], sum[6:8], sum[8:10], sum[10:16]))
}

func (s Service) registerPlan(ctx context.Context, project, run, action c.UUID, output string) error {
	var plan struct {
		Tasks []struct {
			Key        string
			Objective  c.Text
			DoneWhen   []c.Text `json:"done_when"`
			Capability c.Key
			DependsOn  []string `json:"depends_on"`
		}
	}
	if len(output) > 65536 {
		return c.ErrInvalid
	}
	dec := json.NewDecoder(strings.NewReader(output))
	dec.DisallowUnknownFields()
	if dec.Decode(&plan) != nil || dec.Decode(new(any)) != io.EOF || len(plan.Tasks) == 0 || len(plan.Tasks) > 128 {
		return c.ErrInvalid
	}
	dependencies := map[string][]string{}
	for _, t := range plan.Tasks {
		if _, ok := dependencies[t.Key]; ok || !planKey.MatchString(t.Key) || !planKey.MatchString(string(t.Capability)) {
			return c.ErrInvalid
		}
		dependencies[t.Key] = t.DependsOn
	}
	visited := map[string]int{}
	var walk func(string) bool
	walk = func(k string) bool {
		deps, ok := dependencies[k]
		if !ok || visited[k] == 1 {
			return false
		}
		if visited[k] == 2 {
			return true
		}
		visited[k] = 1
		seen := map[string]bool{}
		for _, key := range deps {
			if seen[key] || !walk(key) {
				return false
			}
			seen[key] = true
		}
		visited[k] = 2
		return true
	}
	for k := range dependencies {
		if !walk(k) {
			return c.ErrInvalid
		}
	}
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM public.runs WHERE project_id=$1 AND id=$2 FOR UPDATE", project, run).Scan(&status); err != nil {
		return err
	}
	if status != "running" {
		return errors.New("planning run is inactive")
	}
	for _, t := range plan.Tasks {
		deps := make([]c.UUID, 0, len(t.DependsOn))
		for _, key := range t.DependsOn {
			deps = append(deps, planID(run, key))
		}
		task := c.Task{SchemaVersion: "1.0", TaskID: planID(run, t.Key), RunID: run, Objective: t.Objective, DoneWhen: t.DoneWhen, Capability: t.Capability, DependsOn: deps, Workspace: "private", AttemptLimit: 2}
		body, err := json.Marshal(task)
		if err != nil {
			return err
		}
		if c.Validate("Task", body) != nil {
			return c.ErrInvalid
		}
		var id c.UUID
		err = tx.QueryRowContext(ctx, `INSERT INTO public.subtasks(id,run_id,brief)
    SELECT $1,$2,$3::jsonb WHERE EXISTS(SELECT FROM public.iam_agents a JOIN public.identities i USING(project_id,actor)
      WHERE a.project_id=$4 AND a.approved AND i.active AND $5=ANY(a.capabilities))
    ON CONFLICT(id) DO UPDATE SET brief=EXCLUDED.brief WHERE subtasks.run_id=EXCLUDED.run_id AND subtasks.brief=EXCLUDED.brief RETURNING id`, task.TaskID, run, string(body), project, t.Capability).Scan(&id)
		if errors.Is(err, sql.ErrNoRows) {
			return c.ErrInvalid
		}
		if err != nil {
			return err
		}
	}
	for key, deps := range dependencies {
		for _, dep := range deps {
			if _, err = tx.ExecContext(ctx, "INSERT INTO public.subtask_dependencies(run_id,subtask_id,depends_on_subtask_id) VALUES($1,$2,$3) ON CONFLICT DO NOTHING", run, planID(run, key), planID(run, dep)); err != nil {
				return err
			}
		}
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO public.planner_outputs(action_id,plan) VALUES($1,$2) ON CONFLICT DO NOTHING", action, output); err != nil {
		return err
	}
	var same bool
	if err = tx.QueryRowContext(ctx, "SELECT plan=$2 FROM public.planner_outputs WHERE action_id=$1", action, output).Scan(&same); err != nil || !same {
		return errors.New("plan checkpoint mismatch")
	}
	return tx.Commit()
}
