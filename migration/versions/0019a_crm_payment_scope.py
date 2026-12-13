"""Bind native simulated transfers to an operator-approved beneficiary."""
from alembic import op

revision = "0019a"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE public.crm_trials ADD COLUMN beneficiary text NOT NULL DEFAULT ''")


def downgrade():
    raise RuntimeError("Restore the matching CRM test database snapshot.")
