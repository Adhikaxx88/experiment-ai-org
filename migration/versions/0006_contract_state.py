"""Extend existing project/run/task storage without rewriting historical rows."""
from pathlib import Path
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".up.sql").read_text())


def downgrade() -> None:
    raise RuntimeError("Restore the verified pre-0006 backup. Dropping durable requests could repeat actions.")
