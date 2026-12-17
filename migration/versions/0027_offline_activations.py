"""Persist the Broker's offline activation before dispatch."""
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.offline_activations (
            tenant_id uuid NOT NULL,
            project_id uuid NOT NULL,
            run_id uuid NOT NULL,
            task_id uuid NOT NULL,
            actor text NOT NULL CHECK(actor='buyer'),
            mode text NOT NULL CHECK(mode='offline-purchase-v1'),
            activated_generation bigint NOT NULL CHECK(activated_generation>0),
            PRIMARY KEY(project_id,run_id),
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id),
            FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id),
            FOREIGN KEY(run_id,task_id) REFERENCES public.subtasks(run_id,id),
            FOREIGN KEY(project_id,actor) REFERENCES public.identities(project_id,actor)
        );
        CREATE TRIGGER immutable_offline_activation
        BEFORE UPDATE OR DELETE OR TRUNCATE ON public.offline_activations
        FOR EACH STATEMENT EXECUTE FUNCTION public.broker_immutable();
    """)


def downgrade():
    # An application rollback retains the table. A destructive schema downgrade
    # can race a writer even when the table looks empty.
    raise RuntimeError("Offline activation schema cannot be downgraded; keep 0027 and restore a verified snapshot")
