"""Runtime Broker inputs, admission, revocation and simulated orders."""
from pathlib import Path
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".up.sql").read_text())


def downgrade():
    raise RuntimeError("Reconcile outstanding actions, then restore a verified backup.")
