-- No identity or tenant is implicitly enrolled by this additive migration.
-- Operator provisioning is trusted, private, and not exposed over HTTP.
CREATE TABLE public.iam_projects (
    project_id uuid PRIMARY KEY REFERENCES public.projects(id),
    tenant_id uuid NOT NULL,
    UNIQUE(tenant_id,project_id)
);
CREATE TABLE public.iam_humans (
    project_id uuid NOT NULL REFERENCES public.iam_projects(project_id),
    actor text NOT NULL,
    role text NOT NULL CHECK (role IN ('admin','owner','approver','auditor')),
    active boolean NOT NULL DEFAULT false,
    PRIMARY KEY(project_id,actor),
    FOREIGN KEY(project_id,actor) REFERENCES public.identities(project_id,actor)
);
CREATE TABLE public.iam_models (
    project_id uuid NOT NULL REFERENCES public.iam_projects(project_id),
    alias text NOT NULL CHECK (alias ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    version bigint NOT NULL CHECK(version>0),
    provider text NOT NULL CHECK(provider='codex'),
    native_model text NOT NULL CHECK(native_model ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    capabilities text[] NOT NULL CHECK(cardinality(capabilities) BETWEEN 1 AND 64),
    approved boolean NOT NULL DEFAULT false,
    PRIMARY KEY(project_id,alias,version)
);
CREATE TABLE public.iam_agents (
    project_id uuid NOT NULL REFERENCES public.iam_projects(project_id),
    actor text NOT NULL,
    version bigint NOT NULL CHECK(version>0),
    owner_id text NOT NULL,
    role text NOT NULL CHECK(role ~ '^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$'),
    model_alias text NOT NULL,
    model_version bigint NOT NULL,
    capabilities text[] NOT NULL CHECK(cardinality(capabilities) BETWEEN 1 AND 64),
    approved boolean NOT NULL DEFAULT false,
    PRIMARY KEY(project_id,actor,version),
    FOREIGN KEY(project_id,actor) REFERENCES public.identities(project_id,actor),
    FOREIGN KEY(project_id,owner_id) REFERENCES public.iam_humans(project_id,actor),
    FOREIGN KEY(project_id,model_alias,model_version) REFERENCES public.iam_models(project_id,alias,version),
    CHECK (actor<>owner_id)
);
CREATE TABLE public.iam_tools (
    project_id uuid NOT NULL REFERENCES public.iam_projects(project_id),
    tool_id text NOT NULL CHECK(tool_id ~ '^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$'),
    version bigint NOT NULL CHECK(version>0),
    roles text[] NOT NULL CHECK(cardinality(roles) BETWEEN 1 AND 64),
    capability text NOT NULL CHECK(capability ~ '^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$'),
    risk text NOT NULL CHECK(risk IN ('routine','exploratory','consequential','strategic')),
    -- All adapters in T09 use the closed Foundation ActionRequest v1 envelope.
    -- Per-tool schema extensions must be versioned and reviewed before T10.
    input_schema jsonb NOT NULL CHECK(input_schema='{"contract":"ActionRequest","version":"1.0"}'::jsonb),
    approved boolean NOT NULL DEFAULT false,
    PRIMARY KEY(project_id,tool_id,version)
);
CREATE TABLE public.iam_resources (
    project_id uuid NOT NULL REFERENCES public.iam_projects(project_id),
    resource_id text NOT NULL CHECK(resource_id ~ '^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$'),
    version bigint NOT NULL CHECK(version>0),
    data_class text NOT NULL CHECK(data_class IN ('public','internal','restricted')),
    approved boolean NOT NULL DEFAULT false,
    PRIMARY KEY(project_id,resource_id,version)
);
CREATE TABLE public.iam_keys (
    project_id uuid NOT NULL REFERENCES public.iam_projects(project_id),
    actor text NOT NULL,
    version bigint NOT NULL CHECK(version>0),
    public_key bytea NOT NULL CHECK(octet_length(public_key)=32),
    active boolean NOT NULL DEFAULT false,
    PRIMARY KEY(project_id,actor,version),
    FOREIGN KEY(project_id,actor) REFERENCES public.identities(project_id,actor)
);
CREATE TABLE public.iam_revocations (
    project_id uuid NOT NULL REFERENCES public.iam_projects(project_id),
    actor text NOT NULL,
    assertion_id uuid NOT NULL,
    revoked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(project_id,actor,assertion_id),
    FOREIGN KEY(project_id,actor) REFERENCES public.identities(project_id,actor)
);
CREATE TABLE public.iam_grants (
    grant_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    actor text NOT NULL,
    agent_version bigint NOT NULL,
    tool_id text NOT NULL,
    tool_version bigint NOT NULL,
    resource_id text NOT NULL,
    resource_version bigint NOT NULL,
    data_class text NOT NULL CHECK(data_class IN ('public','internal','restricted')),
    max_cents bigint NOT NULL CHECK(max_cents BETWEEN 0 AND 9007199254740991),
    delegable boolean NOT NULL DEFAULT false,
    parent_id uuid,
    expires_at timestamptz NOT NULL CHECK(isfinite(expires_at)),
    revoked_at timestamptz,
    UNIQUE(project_id,run_id,grant_id),
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id),
    FOREIGN KEY(project_id,actor,agent_version) REFERENCES public.iam_agents(project_id,actor,version),
    FOREIGN KEY(project_id,tool_id,tool_version) REFERENCES public.iam_tools(project_id,tool_id,version),
    FOREIGN KEY(project_id,resource_id,resource_version) REFERENCES public.iam_resources(project_id,resource_id,version),
    FOREIGN KEY(project_id,run_id,parent_id) REFERENCES public.iam_grants(project_id,run_id,grant_id),
    CHECK(parent_id IS NULL OR (parent_id<>grant_id AND NOT delegable))
);
CREATE TABLE public.iam_credentials (
    credential_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    action_id uuid NOT NULL,
    grant_id uuid NOT NULL,
    actor text NOT NULL,
    key_version bigint NOT NULL,
    assertion_id uuid NOT NULL,
    digest bytea NOT NULL UNIQUE CHECK(octet_length(digest)=32),
    policy_version text NOT NULL,
    policy_digest bytea NOT NULL CHECK(octet_length(policy_digest)=32),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL CHECK(isfinite(expires_at)),
    revoked_at timestamptz,
    FOREIGN KEY(project_id,run_id,action_id) REFERENCES public.action_requests(project_id,run_id,id),
    FOREIGN KEY(project_id,run_id,grant_id) REFERENCES public.iam_grants(project_id,run_id,grant_id),
    FOREIGN KEY(project_id,actor,key_version) REFERENCES public.iam_keys(project_id,actor,version),
    FOREIGN KEY(project_id,policy_version) REFERENCES public.policy_versions(project_id,version),
    CHECK(expires_at<=created_at+interval '5 minutes')
);
CREATE UNIQUE INDEX iam_one_active_credential ON public.iam_credentials(project_id,action_id) WHERE revoked_at IS NULL;
CREATE TABLE public.iam_events (
    event_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    trace_id text NOT NULL CHECK(trace_id ~ '^[a-f0-9]{32}$'),
    project_id uuid,
    run_id uuid,
    action_id uuid,
    actor_label text,
    agent_version bigint,
    tool_version bigint,
    model_version bigint,
    kind text NOT NULL CHECK(kind IN ('authorize','issue','use','rotate','revoke','delegate')),
    allowed boolean NOT NULL,
    reason text NOT NULL CHECK(reason IN ('ok','invalid_identity','scope_denied','policy_denied','credential_denied')),
    FOREIGN KEY(project_id,run_id,action_id) REFERENCES public.action_requests(project_id,run_id,id),
    CHECK((project_id IS NULL AND run_id IS NULL AND action_id IS NULL AND actor_label IS NULL)
       OR (project_id IS NOT NULL AND run_id IS NOT NULL AND action_id IS NOT NULL AND actor_label IS NOT NULL))
);
-- Versions are immutable. Retirement is a new, higher unapproved version;
-- never remove the highest version and silently reactivate an older one.
CREATE FUNCTION public.iam_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'immutable IAM history' USING ERRCODE='23514'; END $$;
-- Explicit DDL avoids DB-API placeholder interpretation of PostgreSQL format specifiers.
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_projects
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_agents
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_models
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_tools
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_resources
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_keys
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_revocations
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam BEFORE UPDATE OR DELETE OR TRUNCATE ON public.iam_events
    FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE FUNCTION public.iam_revoke_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION 'IAM history cannot be removed' USING ERRCODE='23514';
    END IF;
    IF OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL OR
       (to_jsonb(NEW)-'revoked_at') IS DISTINCT FROM (to_jsonb(OLD)-'revoked_at') THEN
        RAISE EXCEPTION 'only irreversible revocation permitted' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_iam_grants BEFORE UPDATE OR DELETE ON public.iam_grants FOR EACH ROW EXECUTE FUNCTION public.iam_revoke_only();
CREATE TRIGGER guard_iam_credentials BEFORE UPDATE OR DELETE ON public.iam_credentials FOR EACH ROW EXECUTE FUNCTION public.iam_revoke_only();
CREATE TRIGGER freeze_iam_grants BEFORE TRUNCATE ON public.iam_grants FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
CREATE TRIGGER freeze_iam_credentials BEFORE TRUNCATE ON public.iam_credentials FOR EACH STATEMENT EXECUTE FUNCTION public.iam_immutable();
