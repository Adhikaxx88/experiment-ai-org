package broker

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"os"
	osexec "os/exec"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

func officeAuthorized(ctx context.Context, db lookup, snap registry.Snapshot, v asset) (bool, error) {
	var allowed bool
	err := db.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.office_trials t JOIN public.broker_inputs i USING(project_id,run_id,resource)
 WHERE t.project_id=$1 AND t.run_id=$2 AND t.resource=$3 AND i.id=$4 AND i.tool=$5
 AND (i.tool='office.calendar.create' OR (i.tool IN ('office.mail.get','office.jira.get','office.calendar.get')
 AND (t.allowed_reads -> i.tool) ? (i.content::jsonb->>'id'))))`, snap.Scope.Project, snap.Action.RunID, snap.Action.Resource, v.id, snap.Action.Tool).Scan(&allowed)
	return allowed, err
}

func (s Service) office(ctx context.Context, snap registry.Snapshot, content string) (observation, error) {
	var obs observation
	tx, err := s.DB.BeginTx(ctx, &sql.TxOptions{})
	if err != nil {
		return obs, err
	}
	defer tx.Rollback()
	var state, reads json.RawMessage
	err = tx.QueryRowContext(ctx, "SELECT state,allowed_reads FROM public.office_trials WHERE project_id=$1 AND run_id=$2 AND resource=$3 FOR UPDATE", snap.Scope.Project, snap.Action.RunID, snap.Action.Resource).Scan(&state, &reads)
	if err != nil {
		return obs, err
	}
	payload, err := json.Marshal(map[string]any{"state": state, "allowed_reads": reads, "arguments": json.RawMessage(content), "tool": snap.Action.Tool})
	if err != nil {
		return obs, err
	}
	deadline, cancel := context.WithTimeout(ctx, 8*time.Second)
	defer cancel()
	cmd := osexec.CommandContext(deadline, os.Getenv("NUSA_OFFICE_PYTHON"), "-I", "-B", os.Getenv("NUSA_OFFICE_RUNNER"), os.Getenv("NUSA_OFFICE_MODULES"))
	cmd.Env = []string{"LC_ALL=C.UTF-8"}
	cmd.Stdin = bytes.NewReader(payload)
	raw, err := cmd.Output()
	if err != nil || len(raw) > 4<<20 {
		return obs, errors.New("office simulation failed")
	}
	var next struct {
		State  json.RawMessage
		Result json.RawMessage
	}
	if json.Unmarshal(raw, &next) != nil || len(next.State) == 0 || len(next.Result) == 0 {
		return obs, errors.New("invalid office reply")
	}
	_, err = tx.ExecContext(ctx, "UPDATE public.office_trials SET state=$4::jsonb WHERE project_id=$1 AND run_id=$2 AND resource=$3", snap.Scope.Project, snap.Action.RunID, snap.Action.Resource, string(next.State))
	if err != nil {
		return obs, err
	}
	_, err = tx.ExecContext(ctx, "INSERT INTO public.office_actions VALUES($1,$2,$3,$4,$5::jsonb)", snap.ActionID, snap.Scope.Project, snap.Action.RunID, snap.Action.Resource, string(next.Result))
	if err != nil {
		return obs, err
	}
	obs.output = string(next.Result)
	obs.readback = evidence.ReadBack{Status: "VERIFIED", Source: "read_back", RecordID: snap.ActionID}
	return obs, tx.Commit()
}
