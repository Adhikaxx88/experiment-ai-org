"""T09 IAM metadata and authorization evidence; reuse the canonical T02 identities."""
from pathlib import Path
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".up.sql").read_text())


def downgrade() -> None:
    raise RuntimeError("Disable IAM issuance, reconcile revocations, then restore a verified matching 0008 backup.")
