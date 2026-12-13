"""Allow version-bound quality verification and release in the Broker registry."""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("broker_inputs", "broker_adapters"):
        name = f"{table}_operation_check"
        op.drop_constraint(name, table, schema="public", type_="check")
        op.create_check_constraint(
            name, table,
            "operation IN ('order.create','model.generate','kb.read','sandbox.format-go','sandbox.quote','model.plan','message.send','message.ack','quality.verify','quality.release')",
            schema="public",
        )


    op.execute("""
        CREATE TABLE public.quality_artifacts (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            content text NOT NULL CHECK(octet_length(content) <= 262144),
            sha256 text NOT NULL CHECK(sha256 ~ '^[0-9a-f]{64}
    raise RuntimeError("Restore a verified backup after reconciling active sandbox tasks.")
)
        )
    """)
    op.execute("""
        CREATE TABLE public.quality_verdicts (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            candidate uuid NOT NULL REFERENCES public.quality_artifacts(action_id),
            sha256 text NOT NULL, outcome text NOT NULL CHECK(outcome IN ('VERIFIED','REJECTED','EVALUATOR_ERROR')),
            evaluator text NOT NULL, reason text NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE public.quality_releases (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            verification uuid NOT NULL UNIQUE REFERENCES public.quality_verdicts(action_id),
            project_id uuid NOT NULL, run_id uuid NOT NULL, destination text NOT NULL,
            sha256 text NOT NULL, content text NOT NULL,
            FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id),
            UNIQUE(project_id,run_id,destination)
        )
    """)
    for table in ("quality_artifacts", "quality_verdicts", "quality_releases"):
        op.execute(f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON public.{table} "
                   "FOR EACH ROW EXECUTE FUNCTION public.broker_immutable()")


def downgrade():
    raise RuntimeError("Restore a verified backup after reconciling active sandbox tasks.")
