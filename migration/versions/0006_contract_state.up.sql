-- 0005 can leave pg_catalog first on the same connection. Qualify all relations.
ALTER TABLE public.projects ALTER COLUMN repo_path DROP NOT NULL;
ALTER TABLE public.runs ADD CONSTRAINT uq_runs_project_run UNIQUE(project_id,id),
    DROP CONSTRAINT ck_runs_status,
    ADD CONSTRAINT ck_runs_status CHECK (status IN
        ('queued','running','succeeded','failed','cancelled','waiting_approval','stopping','needs_review'));

-- One accepted case creates one run. Reserve the idempotency key before
-- inserting the parent run, but require both at commit.
CREATE TABLE public.cases (
    project_id uuid NOT NULL REFERENCES public.projects,
    case_id text NOT NULL CHECK (case_id <> ''),
    run_id uuid NOT NULL UNIQUE,
    owner_id text NOT NULL CHECK (owner_id <> ''),
    request_key text NOT NULL CHECK (request_key <> ''),
    config_version text NOT NULL CHECK (config_version <> ''),
    state_version integer NOT NULL DEFAULT 1 CHECK (state_version > 0),
    payload jsonb NOT NULL,
    PRIMARY KEY(project_id,case_id),
    UNIQUE(project_id,owner_id,request_key),
    UNIQUE(project_id,run_id),
    FOREIGN KEY(project_id,run_id) REFERENCES public.runs(project_id,id) DEFERRABLE INITIALLY DEFERRED,
    CHECK ((payload->>'schema_version'='1.0' AND payload->>'case_id'=case_id
        AND payload->>'owner'=owner_id AND payload#>>'{scope,project}'=project_id::text) IS TRUE),
    CHECK (NOT (payload ?| ARRAY['oracle','answer_key','expected_answer']))
);

CREATE TABLE public.identities (
    project_id uuid REFERENCES public.projects,
    actor text CHECK (actor <> ''),
    human_owner text NOT NULL CHECK (human_owner <> ''),
    active boolean NOT NULL DEFAULT false,
    PRIMARY KEY(project_id,actor)
);
CREATE TABLE public.policy_versions (
    project_id uuid REFERENCES public.projects,
    version text CHECK (version <> ''),
    digest bytea NOT NULL CHECK (octet_length(digest)=32),
    PRIMARY KEY(project_id,version)
);
CREATE TABLE public.action_requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    task_id uuid NOT NULL,
    actor text NOT NULL,
    request_key text NOT NULL CHECK (request_key <> ''),
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(run_id,request_key),
    UNIQUE(project_id,run_id,id),
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id),
    FOREIGN KEY(run_id,task_id) REFERENCES public.subtasks(run_id,id),
    FOREIGN KEY(project_id,actor) REFERENCES public.identities,
    CHECK ((payload->>'schema_version'='1.0' AND payload->>'actor'=actor
       AND payload->>'task_id'=task_id::text AND payload->>'run_id'=run_id::text
       AND payload->>'idempotency_key'=request_key) IS TRUE)
);
CREATE TABLE public.action_decisions (
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    action_id uuid PRIMARY KEY,
    policy_version text NOT NULL,
    verdict text NOT NULL CHECK (verdict IN ('ALLOW','DENY','REQUIRE_APPROVAL')),
    payload jsonb NOT NULL,
    UNIQUE(project_id,run_id,action_id,verdict),
    FOREIGN KEY(project_id,run_id,action_id) REFERENCES public.action_requests(project_id,run_id,id),
    FOREIGN KEY(project_id,policy_version) REFERENCES public.policy_versions,
    CHECK ((payload->>'schema_version'='1.0' AND payload->>'action_id'=action_id::text
        AND payload->>'verdict'=verdict AND payload->>'policy_version'=policy_version) IS TRUE)
);
CREATE TABLE public.approvals (
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    action_id uuid PRIMARY KEY,
    verdict text NOT NULL DEFAULT 'REQUIRE_APPROVAL' CHECK (verdict='REQUIRE_APPROVAL'),
    binding_hash bytea NOT NULL CHECK (octet_length(binding_hash)=32),
    status text NOT NULL DEFAULT 'HOLD' CHECK (status IN ('HOLD','APPROVED','DENIED','EXPIRED')),
    expires_at timestamptz NOT NULL,
    FOREIGN KEY(project_id,run_id,action_id,verdict)
        REFERENCES public.action_decisions(project_id,run_id,action_id,verdict)
);
CREATE TABLE public.run_leases (
    project_id uuid NOT NULL,
    run_id uuid PRIMARY KEY,
    holder text NOT NULL CHECK (holder <> ''),
    generation bigint NOT NULL CHECK (generation > 0),
    expires_at timestamptz NOT NULL,
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id)
);

-- Outbox references only. No prompts, tool arguments or evaluator data.
CREATE TABLE public.outbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    action_id uuid,
    kind text NOT NULL CHECK (kind IN ('run.created','action.requested','decision.recorded')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_token uuid,
    lease_until timestamptz,
    delivered_at timestamptz,
    UNIQUE NULLS NOT DISTINCT(run_id,kind,action_id),
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id),
    FOREIGN KEY(project_id,run_id,action_id) REFERENCES public.action_requests(project_id,run_id,id),
    CHECK ((kind='run.created')=(action_id IS NULL)),
    CHECK ((lease_token IS NULL)=(lease_until IS NULL)),
    CHECK (delivered_at IS NULL OR lease_token IS NULL)
);
CREATE INDEX outbox_ready ON public.outbox(project_id,available_at,id) WHERE delivered_at IS NULL;

-- Storage boundaries only. T03 owns event production and audit access.
CREATE TABLE public.receipts (
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    action_id uuid PRIMARY KEY,
    receipt_ref text NOT NULL CHECK (receipt_ref <> ''),
    UNIQUE(project_id,receipt_ref),
    FOREIGN KEY(project_id,run_id,action_id) REFERENCES public.action_requests(project_id,run_id,id)
);
CREATE TABLE public.run_events (
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    seq bigint NOT NULL CHECK (seq > 0),
    event_id uuid NOT NULL UNIQUE,
    kind text NOT NULL CHECK (kind <> ''),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(run_id,seq),
    UNIQUE(project_id,run_id,event_id),
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id)
);
CREATE TABLE public.evidence_refs (
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    event_id uuid NOT NULL,
    artifact_id uuid PRIMARY KEY,
    owner_id text NOT NULL CHECK (owner_id <> ''),
    media_type text NOT NULL CHECK (media_type <> ''),
    checksum bytea NOT NULL CHECK (octet_length(checksum)=32),
    retention_until timestamptz NOT NULL,
    FOREIGN KEY(project_id,run_id,event_id) REFERENCES public.run_events(project_id,run_id,event_id)
);
CREATE TABLE public.benchmark_runs (
    project_id uuid NOT NULL,
    run_id uuid PRIMARY KEY,
    suite text NOT NULL CHECK (suite <> ''),
    dataset_version text NOT NULL CHECK (dataset_version <> ''),
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id)
);
-- No second ledger: scope existing reservation holds through the accepted run.
CREATE VIEW public.run_quota_holds AS
    SELECT c.project_id, c.run_id, r.id AS reservation_id, r.state
    FROM public.cases c JOIN gateway_t09.reservations r ON r.run_id=c.run_id;
