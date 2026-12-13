"""Scoped CRM benchmark trials and immutable tool outcomes."""
from alembic import op

revision = "0019"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("broker_inputs", "broker_adapters"):
        name = f"{table}_operation_check"
        op.drop_constraint(name, table, schema="public", type_="check")
        op.create_check_constraint(name, table,
            "operation IN ('order.create','model.generate','model.plan','kb.read','sandbox.format-go',"
            "'sandbox.quote','message.send','message.ack','quality.verify','quality.release',"
            "'kb.put','kb.get','kb.search','kb.delete','kb.rag','learning.propose','crm.native')", schema="public")
    op.execute("""
        CREATE TABLE public.crm_trials (
            project_id uuid NOT NULL, run_id uuid NOT NULL, resource text NOT NULL, account text NOT NULL,
            case_id text NOT NULL, seed bigint NOT NULL, revision text NOT NULL, initial_state jsonb NOT NULL,
            state jsonb NOT NULL, version bigint NOT NULL DEFAULT 0,
            PRIMARY KEY(project_id,run_id,resource),
            FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id)
        )
    """)
    op.execute("""
        CREATE TABLE public.crm_transactions (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            project_id uuid NOT NULL, run_id uuid NOT NULL, resource text NOT NULL, version bigint NOT NULL,
            tool text NOT NULL, arguments jsonb NOT NULL, result jsonb NOT NULL,
            FOREIGN KEY(project_id,run_id,resource) REFERENCES public.crm_trials,
            UNIQUE(project_id,run_id,resource,version)
        )
    """)
    op.execute("CREATE TRIGGER immutable_crm_transactions BEFORE UPDATE OR DELETE ON public.crm_transactions "
               "FOR EACH ROW EXECUTE FUNCTION public.broker_immutable()")


def downgrade():
    raise RuntimeError("Restore a verified database backup for this revision.")
