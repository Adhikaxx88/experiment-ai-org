"""Allow version-bound agent communication in the Broker registry."""
from alembic import op

revision = "0013"
down_revision = "0012a"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("broker_inputs", "broker_adapters"):
        name = f"{table}_operation_check"
        op.drop_constraint(name, table, schema="public", type_="check")
        op.create_check_constraint(
            name, table,
            "operation IN ('order.create','model.generate','kb.read','sandbox.format-go','sandbox.quote','model.plan','message.send','message.ack')",
            schema="public",
        )


    op.execute("""
        CREATE TABLE public.communication_members (
            project_id uuid NOT NULL, run_id uuid NOT NULL, actor text NOT NULL,
            is_hub boolean NOT NULL DEFAULT false,
            PRIMARY KEY(project_id,run_id,actor),
            FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id),
            FOREIGN KEY(project_id,actor) REFERENCES public.identities
        )
    """)
    op.execute("CREATE UNIQUE INDEX communication_hub ON public.communication_members(project_id,run_id) WHERE is_hub")
    op.execute("""
        CREATE TABLE public.agent_messages (
            message_id uuid PRIMARY KEY, action_id uuid NOT NULL UNIQUE REFERENCES public.broker_dispatch(action_id),
            project_id uuid NOT NULL, run_id uuid NOT NULL, task_id uuid NOT NULL,
            sender text NOT NULL, receiver text NOT NULL, kind text NOT NULL CHECK(kind IN ('context','handoff')),
            context_text text NOT NULL CHECK(octet_length(context_text) BETWEEN 1 AND 8192),
            evidence_action uuid NOT NULL, expires_at timestamptz NOT NULL,
            FOREIGN KEY(project_id,run_id,sender) REFERENCES public.communication_members,
            FOREIGN KEY(project_id,run_id,receiver) REFERENCES public.communication_members,
            FOREIGN KEY(project_id,run_id,evidence_action) REFERENCES public.action_requests(project_id,run_id,id),
            FOREIGN KEY(run_id,task_id) REFERENCES public.subtasks(run_id,id), CHECK(sender<>receiver)
        )
    """)
    op.execute("CREATE UNIQUE INDEX communication_handoff ON public.agent_messages(run_id,task_id) WHERE kind='handoff'")
    op.execute("""
        CREATE TABLE public.message_acknowledgements (
            message_id uuid PRIMARY KEY REFERENCES public.agent_messages,
            action_id uuid NOT NULL UNIQUE REFERENCES public.broker_dispatch(action_id),
            received_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    for table in ("agent_messages", "message_acknowledgements"):
        op.execute(f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON public.{table} "
                   "FOR EACH ROW EXECUTE FUNCTION public.broker_immutable()")


def downgrade():
    raise RuntimeError("Restore a verified backup after reconciling active sandbox tasks.")
