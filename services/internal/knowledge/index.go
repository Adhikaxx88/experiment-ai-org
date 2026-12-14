package knowledge

import (
	"context"
	"database/sql"
	"errors"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"time"
)

func lockIndex(ctx context.Context, tx *sql.Tx, t, p c.UUID, r c.Key) error {
	_, err := tx.ExecContext(ctx, "SELECT pg_advisory_xact_lock(hashtextextended(jsonb_build_array($1::uuid,$2::uuid,$3::text)::text,0))", t, p, r)
	return err
}

const missingVectors = ` FROM public.kb_documents d JOIN public.kb_versions v USING(tenant_id,project_id,resource,document_id)
 JOIN public.kb_version_chunks k USING(tenant_id,project_id,resource,document_id,version)
 WHERE d.tenant_id=$1 AND d.project_id=$2 AND d.resource=$3 AND d.current_version=v.version
 AND v.expires_at>clock_timestamp() AND v.model_checksum<>$4 AND NOT EXISTS(
 SELECT FROM public.kb_embedding_vectors e WHERE (e.tenant_id,e.project_id,e.resource,e.document_id,e.version,e.ordinal,e.fingerprint)=
 (k.tenant_id,k.project_id,k.resource,k.document_id,k.version,k.ordinal,$4))`

// Index uses the operator's explicitly enabled tenant/project/resource, never a worker-provided scope.
// Stage commits one bounded batch. Switch (including rollback) requires complete current coverage.
func (s Store) Index(ctx context.Context, mode, target string) (int, error) {
	p := s.Remote
	if p == nil {
		return 0, errors.New("explicit operator indexing scope required")
	}
	var fp string
	var embed func(string) (string, error)
	switch target {
	case "remote":
		fp = p.fingerprint()
		embed = func(text string) (string, error) { return s.remoteEmbedding(ctx, text) }
	case "local":
		if s.Model == nil {
			return 0, errors.New("local model unavailable")
		}
		fp = s.Model.fingerprint
		embed = s.Model.Embed
	default:
		return 0, errors.New("unknown index profile")
	}
	args := []any{p.Tenant, p.Project, p.Resource, fp}
	tx, err := s.DB.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	if err = lockIndex(ctx, tx, p.Tenant, p.Project, p.Resource); err != nil {
		return 0, err
	}
	if mode == "switch" {
		var missing int
		if err = tx.QueryRowContext(ctx, "SELECT count(*)"+missingVectors, args...).Scan(&missing); err != nil {
			return 0, err
		}
		if missing != 0 {
			return missing, errors.New("incomplete index")
		}
		_, err = tx.ExecContext(ctx, `INSERT INTO public.kb_embedding_profiles VALUES($1,$2,$3,$4)
 ON CONFLICT(tenant_id,project_id,resource) DO UPDATE SET fingerprint=EXCLUDED.fingerprint`, args...)
		if err != nil {
			return 0, err
		}
		return 0, tx.Commit()
	}
	if mode != "stage" {
		return 0, errors.New("unknown index operation")
	}
	rows, err := tx.QueryContext(ctx, "SELECT k.document_id,k.version,k.ordinal,k.content"+missingVectors+" ORDER BY k.document_id,k.ordinal LIMIT 8", args...)
	if err != nil {
		return 0, err
	}
	type chunk struct {
		id               c.UUID
		version, ordinal int
		text             string
	}
	var batch []chunk
	for rows.Next() {
		var v chunk
		if err = rows.Scan(&v.id, &v.version, &v.ordinal, &v.text); err != nil {
			rows.Close()
			return 0, err
		}
		batch = append(batch, v)
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		return 0, err
	}
	for _, v := range batch {
		vec, e := embed(v.text)
		if e != nil {
			return 0, e
		}
		_, e = tx.ExecContext(ctx, "INSERT INTO public.kb_embedding_vectors VALUES($1,$2,$3,$4,$5,$6,$7,$8::public.vector)", p.Tenant, p.Project, p.Resource, v.id, v.version, v.ordinal, fp, vec)
		if e != nil {
			return 0, e
		}
	}
	return len(batch), tx.Commit()
}

func (s Store) remoteEmbedding(ctx context.Context, text string) (string, error) {
	p := s.Remote
	// Charge in a separate committed transaction; a failed or ambiguous remote call
	// remains charged after rollback of document/index changes or process restart.
	budget, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	var n int
	err := s.DB.QueryRowContext(budget, `INSERT INTO public.kb_embedding_usage
 VALUES($1,$2,$3,(clock_timestamp() AT TIME ZONE 'UTC')::date,1)
 ON CONFLICT(tenant_id,project_id,resource,utc_day) DO UPDATE SET requests=kb_embedding_usage.requests+1
 WHERE kb_embedding_usage.requests<100 RETURNING requests`, p.Tenant, p.Project, p.Resource).Scan(&n)
	if err != nil {
		return "", errors.New("embedding quota unavailable or exhausted")
	}
	return p.embed(ctx, text)
}
