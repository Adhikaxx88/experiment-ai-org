"""Scoped office trial state and immutable action outputs."""
from alembic import op

revision = "0020"
down_revision = "0019a"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("broker_inputs", "broker_adapters"):
        name = f"{table}_operation_check"
        op.drop_constraint(name, table, schema="public", type_="check")
        op.create_check_constraint(name, table,
            "operation IN ('order.create','model.generate','model.plan','kb.read','sandbox.format-go',"
            "'sandbox.quote','message.send','message.ack','quality.verify','quality.release',"
            "'kb.put','kb.get','kb.search','kb.delete','kb.rag','learning.propose','crm.native','office.native')", schema="public")
    op.execute("""
        CREATE TABLE public.office_trials (
            project_id uuid NOT NULL, run_id uuid NOT NULL, resource text NOT NULL,
            task_name text NOT NULL, revision text NOT NULL, initial_state jsonb NOT NULL,
            state jsonb NOT NULL, allowed_reads jsonb NOT NULL,
            PRIMARY KEY(project_id,run_id,resource),
            FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id)
        )
    """)
    op.execute("""
        CREATE TABLE public.office_actions (
            action_id uuid PRIMARY KEY REFERENCES public.broker_dispatch(action_id),
            project_id uuid NOT NULL, run_id uuid NOT NULL, resource text NOT NULL, result jsonb NOT NULL,
            FOREIGN KEY(project_id,run_id,resource) REFERENCES public.office_trials
        )
    """)
    op.execute("CREATE TRIGGER immutable_office_actions BEFORE UPDATE OR DELETE ON public.office_actions "
               "FOR EACH ROW EXECUTE FUNCTION public.broker_immutable()")


def downgrade():
    raise RuntimeError("Restore the matching office trial snapshot.")
