"""Expiring document bytes are kept out of immutable action inputs and audit logs."""
from alembic import op

revision = "0016a"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.kb_uploads (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL, project_id uuid NOT NULL,
            resource text NOT NULL, actor text NOT NULL, content text NOT NULL CHECK(octet_length(content) BETWEEN 1 AND 1048576),
            checksum text NOT NULL, expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '1 hour',
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id),
            FOREIGN KEY(project_id,actor) REFERENCES public.identities
        )
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before changing document staging.")
