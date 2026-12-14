"""Separate model-specific embedding indexes from durable document content."""
from alembic import op

revision = "0026"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.product_merge_entries (
            release_id uuid PRIMARY KEY REFERENCES public.quality_releases(action_id),
            tenant_id uuid NOT NULL, project_id uuid NOT NULL, run_id uuid NOT NULL,
            task_id uuid NOT NULL, dependencies uuid[] NOT NULL,
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id),
            UNIQUE(project_id,run_id,task_id)
        );
        CREATE TABLE public.product_merge_batches (
            project_id uuid NOT NULL, run_id uuid NOT NULL, tenant_id uuid NOT NULL,
            base_sha text NOT NULL CHECK(base_sha ~ '^[0-9a-f]{40}$'),
            tested_sha text CHECK(tested_sha ~ '^[0-9a-f]{40}$'),
            members jsonb NOT NULL, verdict text NOT NULL CHECK(verdict IN ('VERIFIED','REJECTED')),
            exclusions jsonb NOT NULL, PRIMARY KEY(project_id,run_id),
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id)
        );
        CREATE TABLE public.kb_embedding_profiles (
            tenant_id uuid NOT NULL, project_id uuid NOT NULL, resource text NOT NULL,
            fingerprint text NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
            PRIMARY KEY(tenant_id,project_id,resource),
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id)
        );
        CREATE TABLE public.kb_embedding_usage (
            tenant_id uuid NOT NULL, project_id uuid NOT NULL, resource text NOT NULL,
            utc_day date NOT NULL, requests integer NOT NULL CHECK(requests BETWEEN 1 AND 100),
            PRIMARY KEY(tenant_id,project_id,resource,utc_day),
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id)
        );
        CREATE TABLE public.kb_embedding_vectors (
            tenant_id uuid NOT NULL, project_id uuid NOT NULL, resource text NOT NULL, document_id uuid NOT NULL,
            version integer NOT NULL, ordinal integer NOT NULL, fingerprint text NOT NULL CHECK(fingerprint ~ '^[0-9a-f]{64}$'),
            embedding public.vector(50) NOT NULL,
            PRIMARY KEY(tenant_id,project_id,resource,document_id,version,ordinal,fingerprint),
            FOREIGN KEY(tenant_id,project_id,resource,document_id,version,ordinal)
                REFERENCES public.kb_version_chunks ON DELETE CASCADE
        )
    """)


def downgrade():
    raise RuntimeError("Restore a verified schema and embedding snapshot.")
