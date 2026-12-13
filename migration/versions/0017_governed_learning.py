"""Operator-owned evaluation suites and owner-approved governance history."""
from alembic import op

revision = "0017"
down_revision = "0016a"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("broker_inputs", "broker_adapters"):
        name = f"{table}_operation_check"
        op.drop_constraint(name, table, schema="public", type_="check")
        op.create_check_constraint(name, table,
            "operation IN ('order.create','model.generate','model.plan','kb.read','sandbox.format-go',"
            "'sandbox.quote','message.send','message.ack','quality.verify','quality.release',"
            "'kb.put','kb.get','kb.search','kb.delete','kb.rag','learning.propose')", schema="public")
    op.execute("""
        CREATE TABLE public.governance_revisions (
            project_id uuid REFERENCES public.projects, id uuid DEFAULT gen_random_uuid(),
            policy bytea NOT NULL, policy_version text NOT NULL, policy_digest text NOT NULL,
            max_parallel integer NOT NULL CHECK(max_parallel BETWEEN 1 AND 128),
            PRIMARY KEY(project_id,id), FOREIGN KEY(project_id,policy_version) REFERENCES public.policy_versions
        )
    """)
    op.execute("""
        CREATE TABLE public.governance_active (
            project_id uuid PRIMARY KEY REFERENCES public.projects, revision uuid NOT NULL, generation bigint NOT NULL,
            FOREIGN KEY(project_id,revision) REFERENCES public.governance_revisions
        )
    """)
    op.execute("""
        CREATE TABLE public.learning_proposals (
            id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id), project_id uuid NOT NULL,
            base uuid NOT NULL, generation bigint NOT NULL, kind text NOT NULL CHECK(kind IN ('learning','policy','configuration')),
            recommendation text NOT NULL, candidate bytea NOT NULL, digest text NOT NULL, evidence_action uuid NOT NULL REFERENCES public.receipts(action_id),
            FOREIGN KEY(project_id,base) REFERENCES public.governance_revisions
        )
    """)
    op.execute("""
        CREATE TABLE public.governance_cases (
            project_id uuid REFERENCES public.projects, id uuid DEFAULT gen_random_uuid(),
            partition text NOT NULL CHECK(partition IN ('regression','holdout')),
            action jsonb NOT NULL, context jsonb NOT NULL, expected text NOT NULL CHECK(expected IN ('ALLOW','DENY','REQUIRE_APPROVAL')),
            min_parallel integer NOT NULL DEFAULT 1 CHECK(min_parallel BETWEEN 1 AND 128), PRIMARY KEY(project_id,id)
        )
    """)
    op.execute("""
        CREATE TABLE public.governance_history (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL, generation bigint NOT NULL,
            previous uuid NOT NULL, revision uuid NOT NULL, owner_actor text NOT NULL, reason text NOT NULL,
            proposal uuid REFERENCES public.learning_proposals, evaluation jsonb NOT NULL, created_at timestamptz DEFAULT clock_timestamp(),
            FOREIGN KEY(project_id,previous) REFERENCES public.governance_revisions,
            FOREIGN KEY(project_id,revision) REFERENCES public.governance_revisions,
            UNIQUE(project_id,generation)
        )
    """)
    for table in ("governance_revisions", "learning_proposals", "governance_history"):
        op.execute(f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON public.{table} "
                   "FOR EACH ROW EXECUTE FUNCTION public.broker_immutable()")


def downgrade():
    raise RuntimeError("Restore a verified backup and its matching policy snapshot.")
