package governance

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"fmt"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/policy"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
)

type Evaluation struct {
	Regression  int    `json:"regression"`
	Holdout     int    `json:"holdout"`
	Failed      int    `json:"failed"`
	SuiteDigest string `json:"suite_digest"`
}

func (e Evaluation) Passed() bool { return e.Regression > 0 && e.Holdout > 0 && e.Failed == 0 }
func evaluate(ctx context.Context, tx *sql.Tx, project c.UUID, engine *policy.Engine, parallel int) (Evaluation, error) {
	var report Evaluation
	h := sha256.New()
	if engine.Conflicts() {
		report.Failed++
	}
	rows, err := tx.QueryContext(ctx, "SELECT id,partition,action,context,expected,min_parallel FROM public.governance_cases WHERE project_id=$1 ORDER BY id FOR SHARE", project)
	if err != nil {
		return report, err
	}
	defer rows.Close()
	for rows.Next() {
		var id c.UUID
		var partition, expected string
		var raw, contextJSON []byte
		var minimum int
		if err := rows.Scan(&id, &partition, &raw, &contextJSON, &expected, &minimum); err != nil {
			return report, err
		}
		if partition == "regression" {
			report.Regression++
		} else {
			report.Holdout++
		}
		record, _ := json.Marshal([]any{id, partition, string(raw), string(contextJSON), expected, minimum})
		h.Write(record)
		var scenario policy.Context
		if json.Unmarshal(contextJSON, &scenario) != nil || scenario.ProjectID != project {
			return report, c.ErrInvalid
		}
		scenario.PolicyVersion = engine.Version()
		scenario.PolicySHA256 = engine.Digest()
		verdict, err := engine.Evaluate(id, raw, scenario)
		if err != nil || string(verdict.Verdict) != expected || parallel < minimum {
			report.Failed++
		}
	}
	report.SuiteDigest = fmt.Sprintf("%x", h.Sum(nil))
	return report, rows.Err()
}

// Change is invoked by the authenticated owner API. Membership is locked in the activation transaction.
func Change(ctx context.Context, db *sql.DB, project c.UUID, owner c.Key, mode string, id c.UUID, digest string, generation int64) (Evaluation, error) {
	var report Evaluation
	tx, err := db.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
	if err != nil {
		return report, err
	}
	defer tx.Rollback()
	var one int
	err = tx.QueryRowContext(ctx, `SELECT 1 FROM public.iam_humans h JOIN public.identities i USING(project_id,actor)
 WHERE h.project_id=$1 AND h.actor=$2 AND h.role='owner' AND h.active AND i.active FOR SHARE OF h,i`, project, owner).Scan(&one)
	if err != nil {
		return report, store.ErrScope
	}
	base, err := Active(ctx, tx, project, true)
	if err != nil || base.Generation != generation {
		return report, store.ErrConflict
	}
	var target c.UUID
	var raw []byte
	var parallel int
	var proposal any
	if mode == "rollback" {
		err = tx.QueryRowContext(ctx, `SELECT r.id,r.policy,r.max_parallel FROM public.governance_history h JOIN public.governance_revisions r ON r.project_id=h.project_id AND r.id=h.previous
 WHERE h.project_id=$1 AND h.id=$2 AND h.revision=$3 AND h.generation=$4 AND r.policy_digest=$5`, project, id, base.ID, generation, digest).Scan(&target, &raw, &parallel)
		if err != nil {
			return report, store.ErrConflict
		}
	} else {
		if mode != "evaluate" && mode != "promote" {
			return report, c.ErrInvalid
		}
		var kind string
		var proposed []byte
		err = tx.QueryRowContext(ctx, `SELECT p.kind,p.candidate FROM public.learning_proposals p JOIN public.broker_dispatch d ON d.action_id=p.id JOIN public.receipts r ON r.action_id=p.id
 WHERE p.project_id=$1 AND p.id=$2 AND p.base=$3 AND p.generation=$4 AND p.digest=$5 AND d.state='COMPLETED'`, project, id, base.ID, generation, digest).Scan(&kind, &proposed)
		if err != nil || kind == "learning" {
			return report, store.ErrConflict
		}
		raw, parallel, err = candidate(kind, proposed, base)
		if err != nil {
			return report, c.ErrInvalid
		}
		proposal = id
	}
	engine, err := policy.Load(raw)
	if err != nil {
		return report, c.ErrInvalid
	}
	report, err = evaluate(ctx, tx, project, engine, parallel)
	if err != nil {
		return report, err
	}
	if !report.Passed() || mode == "evaluate" {
		return report, tx.Commit()
	}
	if mode == "promote" {
		var pinned bool
		err = tx.QueryRowContext(ctx, `WITH inserted AS (INSERT INTO public.policy_versions(project_id,version,digest) VALUES($1,$2,decode($3,'hex')) ON CONFLICT DO NOTHING RETURNING digest)
 SELECT EXISTS(SELECT FROM inserted) OR EXISTS(SELECT FROM public.policy_versions WHERE project_id=$1 AND version=$2 AND digest=decode($3,'hex'))`, project, engine.Version(), engine.Digest()).Scan(&pinned)
		if err != nil || !pinned {
			return report, store.ErrConflict
		}
		err = tx.QueryRowContext(ctx, "INSERT INTO public.governance_revisions(project_id,policy,policy_version,policy_digest,max_parallel) VALUES($1,$2,$3,$4,$5) RETURNING id", project, raw, engine.Version(), engine.Digest(), parallel).Scan(&target)
		if err != nil {
			return report, err
		}
	}
	row, err := tx.ExecContext(ctx, "UPDATE public.governance_active SET revision=$1,generation=generation+1 WHERE project_id=$2 AND revision=$3 AND generation=$4", target, project, base.ID, generation)
	if err != nil {
		return report, err
	}
	n, _ := row.RowsAffected()
	if n != 1 {
		return report, store.ErrConflict
	}
	result, _ := json.Marshal(report)
	_, err = tx.ExecContext(ctx, "INSERT INTO public.governance_history(project_id,generation,previous,revision,owner_actor,reason,proposal,evaluation) VALUES($1,$2,$3,$4,$5,$6,$7,$8::jsonb)", project, generation+1, base.ID, target, owner, mode, proposal, string(result))
	if err != nil {
		return report, err
	}
	return report, tx.Commit()
}
