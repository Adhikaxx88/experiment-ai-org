-- Additive call-unit accounting for Codex subscription. Do not change the
-- historical USD ledger or manufacture dollar values / token counts.
CREATE TABLE gateway_t09.call_quota_runs (
    project_id uuid NOT NULL,
    run_id uuid PRIMARY KEY,
    max_total integer NOT NULL CHECK (max_total BETWEEN 1 AND 1000000),
    max_model integer NOT NULL CHECK (max_model BETWEEN 0 AND max_total),
    max_tool integer NOT NULL CHECK (max_tool BETWEEN 0 AND max_total),
    max_concurrent integer NOT NULL CHECK (max_concurrent BETWEEN 1 AND max_total),
    deadline timestamptz NOT NULL CHECK (isfinite(deadline)),
    UNIQUE(project_id,run_id),
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id)
);
CREATE TABLE gateway_t09.call_quota_agents (
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    agent_id text NOT NULL CHECK (agent_id ~ '^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$'),
    max_total integer NOT NULL CHECK (max_total BETWEEN 1 AND 1000000),
    max_model integer NOT NULL CHECK (max_model BETWEEN 0 AND max_total),
    max_tool integer NOT NULL CHECK (max_tool BETWEEN 0 AND max_total),
    max_concurrent integer NOT NULL CHECK (max_concurrent BETWEEN 1 AND max_total),
    deadline timestamptz NOT NULL CHECK (isfinite(deadline)),
    PRIMARY KEY(project_id,run_id,agent_id),
    FOREIGN KEY(project_id,run_id) REFERENCES gateway_t09.call_quota_runs(project_id,run_id),
    FOREIGN KEY(project_id,agent_id) REFERENCES public.identities(project_id,actor)
);
CREATE TABLE gateway_t09.call_quota_reservations (
    request_id text PRIMARY KEY CHECK (request_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    reservation_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL,
    run_id uuid NOT NULL,
    agent_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('model','judge','tool')),
    fingerprint bytea NOT NULL CHECK (octet_length(fingerprint)=32),
    state text NOT NULL CHECK (state IN ('held','dispatching','settled','released','indeterminate')),
    active boolean NOT NULL,
    lease_token uuid NOT NULL DEFAULT gen_random_uuid(),
    lease_until timestamptz NOT NULL CHECK (isfinite(lease_until)),
    deadline timestamptz NOT NULL CHECK (isfinite(deadline)),
    outcome text CHECK (outcome IN ('completed','failed','cancelled','timed_out','unknown')),
    evidence_ref text CHECK (evidence_ref ~ '^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$'),
    input_tokens bigint CHECK (input_tokens>=0),
    output_tokens bigint CHECK (output_tokens>=0),
    cached_input_tokens bigint CHECK (cached_input_tokens>=0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    dispatched_at timestamptz,
    FOREIGN KEY(project_id,run_id,agent_id)
      REFERENCES gateway_t09.call_quota_agents(project_id,run_id,agent_id),
    CHECK (lease_until<=deadline),
    CHECK ((state IN ('held','dispatching') AND active)
        OR state='indeterminate' OR (state IN ('settled','released') AND NOT active)),
    CHECK ((state IN ('held','released'))=(dispatched_at IS NULL)),
    CHECK ((state IN ('held','dispatching','released'))=(outcome IS NULL)),
    CHECK (state NOT IN ('held','dispatching','released')
           OR (evidence_ref IS NULL AND input_tokens IS NULL AND output_tokens IS NULL AND cached_input_tokens IS NULL)),
    CHECK (state<>'settled' OR evidence_ref IS NOT NULL),
    CHECK (kind<>'tool' OR (input_tokens IS NULL AND output_tokens IS NULL AND cached_input_tokens IS NULL))
);
CREATE INDEX call_quota_by_run ON gateway_t09.call_quota_reservations(project_id,run_id,agent_id,state);
CREATE INDEX call_quota_recover ON gateway_t09.call_quota_reservations(project_id,run_id,lease_until)
    WHERE state IN ('held','dispatching');
CREATE TABLE gateway_t09.call_quota_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id uuid NOT NULL REFERENCES gateway_t09.call_quota_reservations(reservation_id),
    state text NOT NULL,
    active boolean NOT NULL,
    outcome text,
    evidence_ref text,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Provisioned limits are immutable in T07. Changes require a future versioned
-- control-plane workflow; no request can grant itself quota.
CREATE TRIGGER freeze_call_quota_runs BEFORE UPDATE OR DELETE OR TRUNCATE ON gateway_t09.call_quota_runs
    FOR EACH STATEMENT EXECUTE FUNCTION gateway_t09.immutable_row();
CREATE TRIGGER freeze_call_quota_agents BEFORE UPDATE OR DELETE OR TRUNCATE ON gateway_t09.call_quota_agents
    FOR EACH STATEMENT EXECUTE FUNCTION gateway_t09.immutable_row();
CREATE TRIGGER freeze_call_quota_events BEFORE UPDATE OR DELETE OR TRUNCATE ON gateway_t09.call_quota_events
    FOR EACH STATEMENT EXECUTE FUNCTION gateway_t09.immutable_row();

CREATE FUNCTION gateway_t09.guard_call_quota() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION 'call quota reservations are durable' USING ERRCODE='23514';
    END IF;
    IF (NEW.request_id,NEW.reservation_id,NEW.project_id,NEW.run_id,NEW.agent_id,
        NEW.kind,NEW.fingerprint,NEW.lease_token,NEW.deadline,NEW.created_at)
       IS DISTINCT FROM
       (OLD.request_id,OLD.reservation_id,OLD.project_id,OLD.run_id,OLD.agent_id,
        OLD.kind,OLD.fingerprint,OLD.lease_token,OLD.deadline,OLD.created_at)
       OR NOT ((OLD.state='held' AND NEW.state IN ('dispatching','released'))
            OR (OLD.state='dispatching' AND NEW.state IN ('settled','indeterminate'))
            OR (OLD.state='indeterminate' AND NEW.state IN ('indeterminate','settled')))
       OR (OLD.state<>'held' AND
          (NEW.dispatched_at,NEW.lease_until) IS DISTINCT FROM (OLD.dispatched_at,OLD.lease_until))
       OR (OLD.state='indeterminate' AND NOT OLD.active AND NEW.active)
       OR NEW.updated_at<OLD.updated_at THEN
        RAISE EXCEPTION 'invalid call quota transition' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_call_quota BEFORE UPDATE OR DELETE ON gateway_t09.call_quota_reservations
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.guard_call_quota();
CREATE TRIGGER no_truncate_call_quota BEFORE TRUNCATE ON gateway_t09.call_quota_reservations
    FOR EACH STATEMENT EXECUTE FUNCTION gateway_t09.immutable_row();
CREATE FUNCTION gateway_t09.audit_call_quota() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO gateway_t09.call_quota_events(reservation_id,state,active,outcome,evidence_ref)
       VALUES(NEW.reservation_id,NEW.state,NEW.active,NEW.outcome,NEW.evidence_ref);
    RETURN NEW;
END $$;
CREATE TRIGGER audit_call_quota AFTER INSERT OR UPDATE ON gateway_t09.call_quota_reservations
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.audit_call_quota();
