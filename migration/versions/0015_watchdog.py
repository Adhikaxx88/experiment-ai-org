"""Store worker heartbeats, incident causes and restart-safe cancellation progress."""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.worker_heartbeats (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            seen_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("""
        CREATE TABLE public.watchdog_incidents (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            reason text NOT NULL CHECK(reason IN ('REVOKED','CANCELLED','DEADLINE','STALLED')),
            state text NOT NULL DEFAULT 'NEEDS_REVIEW' CHECK(state IN ('NEEDS_REVIEW','CANCELLING','CANCELLED','RECONCILED')),
            detected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            inspected_at timestamptz, next_check timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("CREATE INDEX watchdog_due ON public.watchdog_incidents(next_check) WHERE state IN ('NEEDS_REVIEW','CANCELLING')")


def downgrade():
    raise RuntimeError("Restore a verified backup after resolving outstanding incidents.")
