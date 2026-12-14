"""Governed KB storage, immutable versions and scoped pgvector chunks."""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("broker_inputs", "broker_adapters"):
        name = f"{table}_operation_check"
        op.drop_constraint(name, table, schema="public", type_="check")
        op.create_check_constraint(name, table,
            "operation IN ('order.create','model.generate','model.plan','kb.read','sandbox.format-go',"
            "'sandbox.quote','message.send','message.ack','quality.verify','quality.release',"
            "'kb.put','kb.get','kb.search','kb.delete','kb.rag')", schema="public")
    op.execute("""
        CREATE TABLE public.kb_documents (
            tenant_id uuid NOT NULL, project_id uuid NOT NULL, resource text NOT NULL, document_id uuid NOT NULL,
            owner_actor text NOT NULL, current_version integer NOT NULL CHECK(current_version>0),
            PRIMARY KEY(tenant_id,project_id,resource,document_id),
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id),
            FOREIGN KEY(project_id,owner_actor) REFERENCES public.identities
        )
    """)
    op.execute("""
        CREATE TABLE public.kb_versions (
            tenant_id uuid NOT NULL, project_id uuid NOT NULL, resource text NOT NULL, document_id uuid NOT NULL,
            version integer NOT NULL, source text NOT NULL, checksum text NOT NULL, model_checksum text NOT NULL,
            content text NOT NULL, expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            action_id uuid NOT NULL UNIQUE REFERENCES public.broker_dispatch(action_id),
            PRIMARY KEY(tenant_id,project_id,resource,document_id,version),
            FOREIGN KEY(tenant_id,project_id,resource,document_id) REFERENCES public.kb_documents ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE public.kb_version_chunks (
            tenant_id uuid NOT NULL, project_id uuid NOT NULL, resource text NOT NULL, document_id uuid NOT NULL,
            version integer NOT NULL, ordinal integer NOT NULL, content text NOT NULL, embedding public.vector(50) NOT NULL,
            PRIMARY KEY(tenant_id,project_id,resource,document_id,version,ordinal),
            FOREIGN KEY(tenant_id,project_id,resource,document_id,version) REFERENCES public.kb_versions ON DELETE CASCADE
        )
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before changing the embedding schema.")
