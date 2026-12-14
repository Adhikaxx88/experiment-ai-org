"""T07 subscription call units, without rewriting historical USD accounting."""
from pathlib import Path

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".up.sql").read_text())


def downgrade() -> None:
    raise RuntimeError("Reconcile all call reservations, then restore a verified 0007 backup with its matching application.")
