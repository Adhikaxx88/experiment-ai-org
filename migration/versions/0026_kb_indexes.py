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
        CREATE TABLE public.product_check_profiles (
            tenant_id uuid NOT NULL, project_id uuid PRIMARY KEY,
            rule text NOT NULL CHECK(rule IN ('bytes-v1','sum-v1')),
            field text NOT NULL CHECK(field ~ '^[a-z_]{0,64}$'),
            ceiling bigint NOT NULL CHECK(ceiling BETWEEN 1 AND 9007199254740992),
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id)
        );
        CREATE TABLE public.product_merge_batches (
            project_id uuid NOT NULL, run_id uuid NOT NULL, tenant_id uuid NOT NULL,
            base_sha text NOT NULL CHECK(base_sha ~ '^[0-9a-f]{40}$'),
            tested_sha text CHECK(tested_sha ~ '^[0-9a-f]{40}$'),
            members jsonb NOT NULL, verdict text NOT NULL CHECK(verdict IN ('VERIFIED','REJECTED')),
            check_evidence jsonb NOT NULL, exclusions jsonb NOT NULL, PRIMARY KEY(project_id,run_id),
            FOREIGN KEY(tenant_id,project_id) REFERENCES public.iam_projects(tenant_id,project_id)
        );
        CREATE TRIGGER immutable_product_batch BEFORE UPDATE OR DELETE ON public.product_merge_batches
            FOR EACH ROW EXECUTE FUNCTION public.broker_immutable();
        CREATE VIEW public.product_merge_bindings AS
            SELECT b.*,encode(sha256(convert_to(jsonb_build_array(tenant_id,project_id,run_id,
                 base_sha,tested_sha,members,check_evidence,'refs/heads/simulated-target')::text,'UTF8')),'hex') AS binding
            FROM public.product_merge_batches b WHERE verdict='VERIFIED';
        CREATE TABLE public.product_merge_decisions (
            project_id uuid NOT NULL, run_id uuid NOT NULL, binding text NOT NULL,
            actor text NOT NULL, decision text NOT NULL CHECK(decision IN ('APPROVED','DENIED')),
            expires_at timestamptz NOT NULL, PRIMARY KEY(project_id,run_id),
            FOREIGN KEY(project_id,run_id) REFERENCES public.product_merge_batches
        );
        CREATE TABLE public.product_merge_promotions (
            project_id uuid NOT NULL, run_id uuid NOT NULL, binding text NOT NULL,
            state text NOT NULL CHECK(state IN ('STARTED','PROMOTED','NEEDS_REVIEW','STALE')),
            PRIMARY KEY(project_id,run_id),
            FOREIGN KEY(project_id,run_id) REFERENCES public.product_merge_decisions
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
