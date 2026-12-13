// Package governance manages proposals separately from active project policy.
package governance

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"strings"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/policy"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

type Lookup interface {
	QueryRowContext(context.Context, string, ...any) *sql.Row
}
type Revision struct {
	ID         c.UUID
	Raw        []byte
	Engine     *policy.Engine
	Parallel   int
	Generation int64
}

func Active(ctx context.Context, db Lookup, project c.UUID, lock bool) (Revision, error) {
	var r Revision
	var digest string
	q := `SELECT r.id,r.policy,r.policy_digest,r.max_parallel,a.generation FROM public.governance_active a JOIN public.governance_revisions r ON r.project_id=a.project_id AND r.id=a.revision WHERE a.project_id=$1`
	if lock {
		q += " FOR SHARE OF a"
	}
	err := db.QueryRowContext(ctx, q, project).Scan(&r.ID, &r.Raw, &digest, &r.Parallel, &r.Generation)
	if err != nil {
		return r, err
	}
	r.Engine, err = policy.Load(r.Raw)
	if err == nil && r.Engine.Digest() != digest {
		err = errors.New("active digest mismatch")
	}
	return r, err
}
func Bootstrap(ctx context.Context, db *sql.DB, project c.UUID, raw []byte) error {
	engine, err := policy.Load(raw)
	if err != nil {
		return err
	}
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var id c.UUID
	err = tx.QueryRowContext(ctx, `INSERT INTO public.governance_revisions(project_id,policy,policy_version,policy_digest,max_parallel)
 SELECT project_id,$2,version,$3,128 FROM public.policy_versions WHERE project_id=$1 AND version=$4 AND encode(digest,'hex')=$3 RETURNING id`, project, raw, engine.Digest(), engine.Version()).Scan(&id)
	if err != nil {
		return err
	}
	_, err = tx.ExecContext(ctx, "INSERT INTO public.governance_active VALUES($1,$2,1)", project, id)
	if err != nil {
		return err
	}
	return tx.Commit()
}

type Proposal struct {
	Kind           string          `json:"kind"`
	Base           c.UUID          `json:"base"`
	Recommendation string          `json:"recommendation"`
	Candidate      json.RawMessage `json:"candidate"`
	Evidence       c.UUID          `json:"evidence_action"`
}

func closed(raw []byte, v any) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if dec.Decode(v) != nil || dec.Decode(new(any)) != io.EOF {
		return c.ErrInvalid
	}
	return nil
}
func candidate(kind string, raw []byte, base Revision) ([]byte, int, error) {
	switch kind {
	case "policy":
		e, err := policy.Load(raw)
		if err != nil {
			return nil, 0, err
		}
		if e.Version() == base.Engine.Version() {
			return nil, 0, errors.New("policy version already active")
		}
		return raw, base.Parallel, nil
	case "configuration":
		var cfg struct {
			MaxParallel int `json:"max_parallel"`
		}
		if closed(raw, &cfg) != nil || cfg.MaxParallel < 1 || cfg.MaxParallel > 128 {
			return nil, 0, c.ErrInvalid
		}
		return base.Raw, cfg.MaxParallel, nil
	case "learning":
		if string(raw) != "null" {
			return nil, 0, c.ErrInvalid
		}
		return base.Raw, base.Parallel, nil
	default:
		return nil, 0, c.ErrInvalid
	}
}
func Propose(ctx context.Context, db *sql.DB, snap registry.Snapshot, content string) (string, error) {
	var p Proposal
	if closed([]byte(content), &p) != nil || strings.TrimSpace(p.Recommendation) == "" || len(p.Recommendation) > 4096 {
		return "", c.ErrInvalid
	}
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return "", err
	}
	defer tx.Rollback()
	base, err := Active(ctx, tx, snap.Scope.Project, true)
	if err != nil || base.ID != p.Base {
		return "", errors.New("stale proposal base")
	}
	if _, _, err = candidate(p.Kind, p.Candidate, base); err != nil {
		return "", err
	}
	digest := fmt.Sprintf("%x", sha256.Sum256([]byte(content)))
	var id c.UUID
	err = tx.QueryRowContext(ctx, `INSERT INTO public.learning_proposals(id,project_id,base,generation,kind,recommendation,candidate,digest,evidence_action)
 SELECT $1,$2,$3,$4,$5,$6,$7,$8,r.action_id FROM public.receipts r WHERE r.project_id=$2 AND r.run_id=$9 AND r.action_id=$10 RETURNING id`, snap.ActionID, snap.Scope.Project, base.ID, base.Generation, p.Kind, p.Recommendation, []byte(p.Candidate), digest, snap.Action.RunID, p.Evidence).Scan(&id)
	if err != nil {
		return "", err
	}
	b, _ := json.Marshal(map[string]any{"proposal": id, "digest": digest, "base": base.ID, "generation": base.Generation})
	return string(b), tx.Commit()
}
