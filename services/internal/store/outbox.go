package store

import (
	"context"
	"database/sql"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

// Message.ID stays stable across deliveries. A lease token belongs to one
// delivery only. Consumers deduplicate by ID, even after an ACK is lost.
type Message struct {
	ID, Project, Run, Token c.UUID
	Action                  sql.NullString
	Kind                    string
	Attempts                int
}

func (s Store) Claim(ctx context.Context, project c.UUID) (Message, error) {
	var m Message
	err := s.DB.QueryRowContext(ctx, `WITH candidate AS (
   SELECT id FROM public.outbox WHERE project_id=$1 AND delivered_at IS NULL
   AND available_at<=now() AND (lease_until IS NULL OR lease_until<=now())
   ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1
 ) UPDATE public.outbox o SET attempts=attempts+1,lease_token=gen_random_uuid(),
 lease_until=now()+interval '30 seconds' FROM candidate WHERE o.id=candidate.id
 RETURNING o.id,project_id,run_id,action_id,lease_token,kind,attempts`, project).
		Scan(&m.ID, &m.Project, &m.Run, &m.Action, &m.Token, &m.Kind, &m.Attempts)
	return m, err
}

// Finish fences stale consumers and backs off retries up to 256 seconds.
func (s Store) Finish(ctx context.Context, m Message, delivered bool) error {
	result, err := s.DB.ExecContext(ctx, `UPDATE public.outbox SET lease_token=NULL,lease_until=NULL,
   delivered_at=CASE WHEN $4 THEN now() END,
   available_at=CASE WHEN $4 THEN available_at ELSE now()+make_interval(secs=>1<<LEAST(attempts-1,8)) END
   WHERE project_id=$1 AND id=$2 AND lease_token=$3 AND lease_until>now() AND delivered_at IS NULL`,
		m.Project, m.ID, m.Token, delivered)
	if err != nil {
		return err
	}
	n, err := result.RowsAffected()
	if err == nil && n != 1 {
		return ErrConflict
	}
	return err
}
