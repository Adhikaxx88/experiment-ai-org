"""T03 append-only evidence for new events. Keep legacy rows unclassified."""
from pathlib import Path
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".up.sql").read_text())


def downgrade() -> None:
    raise RuntimeError("Reconcile evidence and restore a verified 0006 backup with its matching application.")
