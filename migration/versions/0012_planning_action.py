"""Allow version-bound planning operations in the Broker registry."""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("broker_inputs", "broker_adapters"):
        name = f"{table}_operation_check"
        op.drop_constraint(name, table, schema="public", type_="check")
        op.create_check_constraint(
            name, table,
            "operation IN ('order.create','model.generate','kb.read','sandbox.format-go','sandbox.quote','model.plan')",
            schema="public",
        )


def downgrade():
    raise RuntimeError("Restore a verified backup after reconciling active sandbox tasks.")
