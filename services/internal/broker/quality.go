package broker

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/sandbox"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/sandboxrunner"
)

type qualityInput struct {
	Candidate    c.UUID `json:"candidate"`
	Verification c.UUID `json:"verification"`
	Digest       string `json:"sha256"`
	Destination  c.Key  `json:"destination"`
}

func (s Service) quality(ctx context.Context, snap registry.Snapshot, op, content string) (observation, error) {
	var obs observation
	var in qualityInput
	if decodeMessage(content, &in) != nil {
		return obs, c.ErrInvalid
	}
	tx, err := s.DB.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
	if err != nil {
		return obs, err
	}
	defer tx.Rollback()
	if op == "quality.verify" {
		if !validMessageID(in.Candidate) || in.Verification != "" || in.Destination != "" {
			return obs, c.ErrInvalid
		}
		var artifact, digest, input, operation string
		err = tx.QueryRowContext(ctx, `SELECT a.content,a.sha256,i.content,i.operation FROM public.quality_artifacts a JOIN public.broker_dispatch d USING(action_id)
 JOIN public.action_requests q ON q.id=d.action_id JOIN public.broker_inputs i ON i.id=d.input_id JOIN public.receipts r ON r.action_id=d.action_id
 WHERE d.project_id=$1 AND d.run_id=$2 AND d.action_id=$3 AND q.actor<>$4 AND d.state='COMPLETED' AND q.task_id=$5`, snap.Scope.Project, snap.Action.RunID, in.Candidate, snap.Scope.Actor, snap.Action.TaskID).Scan(&artifact, &digest, &input, &operation)
		if err != nil {
			return obs, err
		}
		verdict, reason := "EVALUATOR_ERROR", "unsupported_domain"
		for _, pack := range sandbox.Manifests() {
			if operation == "sandbox."+pack.Tool {
				verdict, reason = "VERIFIED", "domain_readback"
				if in.Digest != digest || fmt.Sprintf("%x", sha256.Sum256([]byte(artifact))) != digest || sandboxrunner.Verify(pack.DomainID, pack.Tool, input, artifact) != nil {
					verdict, reason = "REJECTED", "artifact_mismatch"
				}
				break
			}
		}
		_, err = tx.ExecContext(ctx, "INSERT INTO public.quality_verdicts(action_id,candidate,sha256,outcome,evaluator,reason) VALUES($1,$2,$3,$4,$5,$6)", snap.ActionID, in.Candidate, digest, verdict, snap.Scope.Actor, reason)
		if err != nil {
			return obs, err
		}
		b, _ := json.Marshal(map[string]string{"verdict": verdict, "reason": reason, "sha256": digest, "candidate": string(in.Candidate)})
		obs.output = string(b)
	} else {
		dest, _ := json.Marshal(in.Destination)
		if !validMessageID(in.Verification) || in.Candidate != "" || c.Validate("Key", dest) != nil {
			return obs, c.ErrInvalid
		}
		err = tx.QueryRowContext(ctx, `INSERT INTO public.quality_releases(action_id,verification,project_id,run_id,destination,sha256,content)
 SELECT $1,v.action_id,d.project_id,d.run_id,$2,v.sha256,a.content FROM public.quality_verdicts v JOIN public.quality_artifacts a ON a.action_id=v.candidate
 JOIN public.broker_dispatch d ON d.action_id=v.action_id JOIN public.receipts r ON r.action_id=v.action_id JOIN public.action_requests q ON q.id=v.action_id
 WHERE v.action_id=$3 AND d.project_id=$4 AND d.run_id=$5 AND q.task_id=$6 AND d.state='COMPLETED' AND v.outcome='VERIFIED' AND a.sha256=v.sha256 AND v.sha256=$7
 AND NOT EXISTS(SELECT FROM public.subtask_dependencies dep WHERE dep.run_id=d.run_id AND dep.subtask_id=q.task_id
  AND NOT EXISTS(SELECT FROM public.quality_releases prior JOIN public.action_requests prior_action ON prior_action.id=prior.action_id
                 WHERE prior.run_id=d.run_id AND prior.project_id=d.project_id AND prior_action.task_id=dep.depends_on_subtask_id))
 AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id IN(v.action_id,v.candidate))
 RETURNING sha256`, snap.ActionID, in.Destination, in.Verification, snap.Scope.Project, snap.Action.RunID, snap.Action.TaskID, in.Digest).Scan(&obs.output)
		if err != nil {
			return obs, errors.Join(errors.New("release held"), err)
		}
		if strings.HasPrefix(string(in.Destination), "product.") {
			_, err = tx.ExecContext(ctx, `INSERT INTO public.product_merge_entries
				(release_id,tenant_id,project_id,run_id,task_id,dependencies)
				VALUES($1,$2,$3,$4,$5,ARRAY(SELECT depends_on_subtask_id
				FROM public.subtask_dependencies WHERE run_id=$4 AND subtask_id=$5
				ORDER BY depends_on_subtask_id))`, snap.ActionID, snap.Scope.Tenant, snap.Scope.Project, snap.Action.RunID, snap.Action.TaskID)
			if err != nil {
				return obs, err
			}
		}
	}
	obs.readback.Status = "VERIFIED"
	obs.readback.Source = "read_back"
	obs.readback.RecordID = snap.ActionID
	return obs, tx.Commit()
}

func qualityAuthorized(ctx context.Context, db lookup, snap registry.Snapshot, v asset) (bool, error) {
	if v.operation != "quality.verify" && v.operation != "quality.release" {
		return true, nil
	}
	var raw string
	if err := db.QueryRowContext(ctx, "SELECT content FROM public.broker_inputs WHERE id=$1 AND project_id=$2 AND run_id=$3", v.id, snap.Scope.Project, snap.Action.RunID).Scan(&raw); err != nil {
		return false, err
	}
	var in qualityInput
	var ok bool
	if decodeMessage(raw, &in) != nil || len(in.Digest) != 64 {
		return false, nil
	}
	if v.operation == "quality.verify" {
		if !validMessageID(in.Candidate) || in.Verification != "" || in.Destination != "" {
			return false, nil
		}
		err := db.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.quality_artifacts a JOIN public.broker_dispatch d USING(action_id)
 JOIN public.action_requests q ON q.id=d.action_id JOIN public.receipts r ON r.action_id=d.action_id
 WHERE d.project_id=$1 AND d.run_id=$2 AND q.task_id=$3 AND a.action_id=$4 AND q.actor<>$5 AND d.state='COMPLETED'
 AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id=a.action_id))`, snap.Scope.Project, snap.Action.RunID, snap.Action.TaskID, in.Candidate, snap.Scope.Actor).Scan(&ok)
		return ok, err
	}
	dest, _ := json.Marshal(in.Destination)
	if !validMessageID(in.Verification) || in.Candidate != "" || c.Validate("Key", dest) != nil {
		return false, nil
	}
	err := db.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.quality_verdicts v JOIN public.broker_dispatch d USING(action_id)
 JOIN public.action_requests q ON q.id=d.action_id JOIN public.receipts r ON r.action_id=d.action_id
 WHERE d.project_id=$1 AND d.run_id=$2 AND q.task_id=$3 AND v.action_id=$4 AND v.sha256=$5 AND v.outcome='VERIFIED' AND d.state='COMPLETED'
 AND NOT EXISTS(SELECT FROM public.quality_releases WHERE verification=$4 OR (project_id=$1 AND run_id=$2 AND destination=$6))
 AND NOT EXISTS(SELECT FROM public.broker_revocations WHERE action_id IN(v.action_id,v.candidate))
 AND NOT EXISTS(SELECT FROM public.subtask_dependencies dep WHERE dep.run_id=d.run_id AND dep.subtask_id=q.task_id
 AND NOT EXISTS(SELECT FROM public.quality_releases prior JOIN public.action_requests prior_action ON prior_action.id=prior.action_id
 WHERE prior.run_id=d.run_id AND prior.project_id=d.project_id AND prior_action.task_id=dep.depends_on_subtask_id)))`, snap.Scope.Project, snap.Action.RunID, snap.Action.TaskID, in.Verification, in.Digest, in.Destination).Scan(&ok)
	return ok, err
}
