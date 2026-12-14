"""Store the verified plan behind its original Broker action for authorized replay."""
from alembic import op

revision = "0012a"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.planner_outputs (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            plan text NOT NULL CHECK (octet_length(plan) BETWEEN 1 AND 65536)
        )
    """)
    op.execute("""
        CREATE TRIGGER immutable_planner_output BEFORE UPDATE OR DELETE ON public.planner_outputs
        FOR EACH ROW EXECUTE FUNCTION public.broker_immutable()
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup after reconciling planning actions.")
