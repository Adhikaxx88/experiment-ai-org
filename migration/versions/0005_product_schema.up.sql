CREATE TABLE gateway_t09.budget_scopes (
    scope_id text COLLATE "C" NOT NULL CHECK (btrim(scope_id) <> '') PRIMARY KEY, anchor_at timestamptz NOT NULL CHECK (isfinite(anchor_at)),
    period_seconds integer NOT NULL CHECK (period_seconds > 0),
    admission_blocked boolean NOT NULL, block_reason text COLLATE "C" CHECK (btrim(block_reason) <> ''),
    CHECK (admission_blocked = (block_reason IS NOT NULL))
);
CREATE TABLE gateway_t09.budget_windows (
    id uuid PRIMARY KEY, scope_id text COLLATE "C" NOT NULL REFERENCES gateway_t09.budget_scopes,
    starts_at timestamptz NOT NULL CHECK (isfinite(starts_at)), ends_at timestamptz NOT NULL CHECK (isfinite(ends_at)), cap_usd numeric(30,15) NOT NULL CHECK (cap_usd BETWEEN 0 AND 999999999999999.999999999999999), native_margin_usd numeric(30,15) NOT NULL CHECK (native_margin_usd BETWEEN 0 AND 999999999999999.999999999999999),
    opening_spend_usd numeric(30,15) NOT NULL CHECK (opening_spend_usd BETWEEN 0 AND 999999999999999.999999999999999), opening_cutoff_at timestamptz NOT NULL CHECK (isfinite(opening_cutoff_at)), opening_evidence_ref text COLLATE "C" NOT NULL CHECK (btrim(opening_evidence_ref) <> ''),
    CHECK (starts_at <= opening_cutoff_at AND opening_cutoff_at < ends_at),
    CHECK (native_margin_usd > 0 AND native_margin_usd < cap_usd),
    UNIQUE (scope_id, starts_at), UNIQUE (scope_id, id),
    EXCLUDE USING gist (scope_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&)
);
CREATE TABLE gateway_t09.budget_run_accounts (
    run_id uuid PRIMARY KEY REFERENCES public.runs(id),
    scope_id text COLLATE "C" NOT NULL REFERENCES gateway_t09.budget_scopes,
    cap_usd numeric(30,15) NOT NULL CHECK (cap_usd BETWEEN 0 AND 999999999999999.999999999999999), native_margin_usd numeric(30,15) NOT NULL CHECK (native_margin_usd BETWEEN 0 AND 999999999999999.999999999999999), opening_spend_usd numeric(30,15) NOT NULL CHECK (opening_spend_usd BETWEEN 0 AND 999999999999999.999999999999999),
    opened_at timestamptz NOT NULL CHECK (isfinite(opened_at)), opening_evidence_ref text COLLATE "C" NOT NULL CHECK (btrim(opening_evidence_ref) <> ''),
    CHECK (native_margin_usd > 0 AND native_margin_usd < cap_usd),
    UNIQUE (scope_id, run_id)
);
CREATE TABLE gateway_t09.budget_opening_receipts (
    native_request_id text COLLATE "C" NOT NULL CHECK (btrim(native_request_id) <> '') PRIMARY KEY,
    scope_id text COLLATE "C" NOT NULL REFERENCES gateway_t09.budget_scopes,
    window_id uuid, run_id uuid, key_hash text COLLATE "C" NOT NULL CHECK (btrim(key_hash) <> '') CHECK (key_hash ~ '^[0-9a-f]{64}$'),
    native_spend_usd numeric NOT NULL CHECK (native_spend_usd BETWEEN 0 AND 999999999999999.999999999999999),
    accounted_usd numeric(30,15) NOT NULL CHECK (accounted_usd BETWEEN 0 AND 999999999999999.999999999999999), observed_at timestamptz NOT NULL CHECK (isfinite(observed_at)),
    CHECK (accounted_usd = ceil(native_spend_usd * 1e15) * 0.000000000000001),
    CHECK (window_id IS NOT NULL OR run_id IS NOT NULL),
    FOREIGN KEY (scope_id, window_id) REFERENCES gateway_t09.budget_windows(scope_id, id),
    FOREIGN KEY (scope_id, run_id) REFERENCES gateway_t09.budget_run_accounts(scope_id, run_id)
);
CREATE TABLE gateway_t09.reservations (
    id uuid PRIMARY KEY, scope_id text COLLATE "C" NOT NULL,
    admitted_window_id uuid NOT NULL, settled_window_id uuid, run_id uuid NOT NULL,
    key_hash text COLLATE "C" NOT NULL CHECK (btrim(key_hash) <> '') CHECK (key_hash ~ '^[0-9a-f]{64}$'), fingerprint text COLLATE "C" NOT NULL CHECK (btrim(fingerprint) <> '') CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
    operation text NOT NULL CHECK (operation IN ('generation', 'embedding')),
    deployment text COLLATE "C" NOT NULL CHECK (btrim(deployment) <> ''), config_version text COLLATE "C" NOT NULL CHECK (btrim(config_version) <> ''), price_version text COLLATE "C" NOT NULL CHECK (btrim(price_version) <> ''), tokenizer_version text COLLATE "C" NOT NULL CHECK (btrim(tokenizer_version) <> ''),
    input_tokens_bound bigint NOT NULL CHECK (input_tokens_bound >= 0),
    max_tokens integer, input_usd_per_million numeric(30,15) NOT NULL CHECK (input_usd_per_million BETWEEN 0 AND 999999999999999.999999999999999), output_usd_per_million numeric(30,15) NOT NULL CHECK (output_usd_per_million BETWEEN 0 AND 999999999999999.999999999999999),
    fixed_usd numeric(30,15) NOT NULL CHECK (fixed_usd BETWEEN 0 AND 999999999999999.999999999999999), reserved_usd numeric(30,15) NOT NULL CHECK (reserved_usd BETWEEN 0 AND 999999999999999.999999999999999), actual_usd numeric(30,15) CHECK (actual_usd BETWEEN 0 AND 999999999999999.999999999999999),
    state text NOT NULL, admitted_at timestamptz NOT NULL CHECK (isfinite(admitted_at)), updated_at timestamptz NOT NULL CHECK (isfinite(updated_at)), expires_at timestamptz NOT NULL CHECK (isfinite(expires_at)),
    dispatch_started_at timestamptz CHECK (isfinite(dispatch_started_at)), resolved_at timestamptz CHECK (isfinite(resolved_at)), observed_native_request_id text COLLATE "C" CHECK (btrim(observed_native_request_id) <> ''),
    native_correlation text COLLATE "C" CHECK (btrim(native_correlation) <> ''), evidence_kind text COLLATE "C" CHECK (btrim(evidence_kind) <> ''), evidence_ref text COLLATE "C" CHECK (btrim(evidence_ref) <> ''),
    native_correlation_written_xid xid8,
    UNIQUE (run_id, id),
    FOREIGN KEY (scope_id, admitted_window_id) REFERENCES gateway_t09.budget_windows(scope_id, id),
    FOREIGN KEY (scope_id, settled_window_id) REFERENCES gateway_t09.budget_windows(scope_id, id),
    FOREIGN KEY (scope_id, run_id) REFERENCES gateway_t09.budget_run_accounts(scope_id, run_id),
    CHECK ((operation = 'generation' AND max_tokens IS NOT NULL AND max_tokens > 0)
        OR (operation = 'embedding' AND max_tokens IS NULL AND output_usd_per_million = 0)),
    CHECK (reserved_usd = ceil((fixed_usd +
        (input_tokens_bound * input_usd_per_million + coalesce(max_tokens,0) * output_usd_per_million)
            * 0.000001) * 1e15) * 0.000000000000001),
    CHECK (admitted_at < expires_at AND admitted_at <= updated_at),
    CHECK (dispatch_started_at BETWEEN admitted_at AND updated_at),
    CHECK (resolved_at BETWEEN coalesce(dispatch_started_at, admitted_at) AND updated_at),
    CHECK (native_correlation = id::text),
    CHECK ((native_correlation IS NULL) = (native_correlation_written_xid IS NULL)),
    CHECK (dispatch_started_at IS NULL OR native_correlation IS NOT NULL),
    CHECK ((
        CASE state
        WHEN 'held' THEN dispatch_started_at IS NULL AND resolved_at IS NULL
            AND settled_window_id IS NULL AND actual_usd IS NULL
            AND observed_native_request_id IS NULL AND evidence_kind IS NULL AND evidence_ref IS NULL
        WHEN 'dispatching' THEN dispatch_started_at IS NOT NULL AND resolved_at IS NULL
            AND settled_window_id IS NULL AND actual_usd IS NULL AND evidence_kind IS NULL AND evidence_ref IS NULL
        WHEN 'indeterminate' THEN dispatch_started_at IS NOT NULL AND resolved_at IS NULL
            AND settled_window_id IS NULL AND actual_usd IS NULL AND evidence_kind IS NULL AND evidence_ref IS NULL
        WHEN 'settled' THEN dispatch_started_at IS NOT NULL AND resolved_at IS NOT NULL
            AND settled_window_id IS NOT NULL AND actual_usd IS NOT NULL
            AND evidence_kind = 'native_receipt' AND evidence_ref IS NOT NULL
        WHEN 'released' THEN resolved_at IS NOT NULL AND settled_window_id IS NULL AND actual_usd IS NULL
            AND evidence_ref IS NOT NULL AND (
                (evidence_kind = 'never_claimed' AND dispatch_started_at IS NULL AND observed_native_request_id IS NULL)
                OR (evidence_kind = 'native_final_no_charge' AND dispatch_started_at IS NOT NULL))
        WHEN 'written_off' THEN dispatch_started_at IS NOT NULL AND resolved_at IS NOT NULL
            AND settled_window_id IS NULL AND actual_usd IS NULL
            AND evidence_kind = 'operator_writeoff' AND evidence_ref IS NOT NULL
        ELSE false END) IS TRUE)
);
CREATE TABLE gateway_t09.reservation_release_audit (
    reservation_id uuid PRIMARY KEY REFERENCES gateway_t09.reservations,
    scope_id text COLLATE "C" NOT NULL, accounted_window_id uuid NOT NULL,
    released_at timestamptz NOT NULL CHECK (isfinite(released_at)), released_usd numeric(30,15) NOT NULL CHECK (released_usd BETWEEN 0 AND 999999999999999.999999999999999),
    release_kind text NOT NULL CHECK (release_kind IN ('never_claimed', 'native_final_no_charge')),
    evidence_ref text COLLATE "C" NOT NULL CHECK (btrim(evidence_ref) <> ''), decided_by text COLLATE "C" NOT NULL CHECK (btrim(decided_by) <> ''),
    FOREIGN KEY (scope_id, accounted_window_id) REFERENCES gateway_t09.budget_windows(scope_id, id)
);
CREATE TABLE gateway_t09.reservation_writeoff_audit (
    reservation_id uuid PRIMARY KEY REFERENCES gateway_t09.reservations,
    scope_id text COLLATE "C" NOT NULL, accounted_window_id uuid NOT NULL,
    written_off_at timestamptz NOT NULL CHECK (isfinite(written_off_at)), written_off_usd numeric(30,15) NOT NULL CHECK (written_off_usd BETWEEN 0 AND 999999999999999.999999999999999),
    decided_by text COLLATE "C" NOT NULL CHECK (btrim(decided_by) <> ''), reason text COLLATE "C" NOT NULL CHECK (btrim(reason) <> ''),
    FOREIGN KEY (scope_id, accounted_window_id) REFERENCES gateway_t09.budget_windows(scope_id, id)
);
ALTER TABLE gateway_t09.attempts
    ADD COLUMN reservation_id uuid UNIQUE,
    ALTER COLUMN subtask_id DROP NOT NULL,
    ALTER COLUMN tier DROP NOT NULL,
    ALTER COLUMN attempt_no DROP NOT NULL,
    ADD FOREIGN KEY (run_id, reservation_id) REFERENCES gateway_t09.reservations(run_id, id),
    ADD CHECK ((
        CASE WHEN reservation_id IS NULL THEN subtask_id IS NOT NULL AND tier IS NOT NULL AND attempt_no IS NOT NULL
        ELSE native_request_id IS NOT NULL AND btrim(native_request_id) <> ''
            AND routed_model IS NOT NULL AND btrim(routed_model) <> ''
            AND cost_usd BETWEEN 0 AND 999999999999999.999999999999999
            AND input_tokens >= 0 AND output_tokens >= 0 AND total_tokens >= 0
            AND (attempt_no IS NULL OR attempt_no > 0)
        END) IS TRUE);

CREATE INDEX reservations_carry ON gateway_t09.reservations(scope_id, id)
    WHERE state IN ('held','dispatching','indeterminate');
CREATE INDEX reservations_run_state ON gateway_t09.reservations(run_id, state);
CREATE INDEX reservations_recovery ON gateway_t09.reservations(expires_at, id)
    WHERE state IN ('held','dispatching','indeterminate');
CREATE INDEX reservations_native_hint ON gateway_t09.reservations(key_hash, observed_native_request_id)
    WHERE observed_native_request_id IS NOT NULL;
CREATE INDEX reservations_settled_window ON gateway_t09.reservations(settled_window_id) WHERE settled_window_id IS NOT NULL;
CREATE UNIQUE INDEX reservations_native_mapping ON gateway_t09.reservations(scope_id, key_hash, native_correlation)
    WHERE native_correlation IS NOT NULL;
CREATE INDEX opening_receipts_window ON gateway_t09.budget_opening_receipts(window_id);
CREATE INDEX opening_receipts_run ON gateway_t09.budget_opening_receipts(run_id);
CREATE INDEX writeoff_accounting_window ON gateway_t09.reservation_writeoff_audit(scope_id, accounted_window_id);

CREATE FUNCTION gateway_t09.immutable_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable % row', TG_TABLE_NAME USING ERRCODE = '23514';
END $$;
CREATE TRIGGER immutable_window BEFORE UPDATE OR DELETE ON gateway_t09.budget_windows
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.immutable_row();
CREATE TRIGGER immutable_run_account BEFORE UPDATE OR DELETE ON gateway_t09.budget_run_accounts
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.immutable_row();

CREATE FUNCTION gateway_t09.guard_scope() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR (NEW.scope_id, NEW.anchor_at, NEW.period_seconds)
        IS DISTINCT FROM (OLD.scope_id, OLD.anchor_at, OLD.period_seconds) THEN
        RAISE EXCEPTION 'immutable budget scope identity and schedule' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_scope BEFORE UPDATE OR DELETE ON gateway_t09.budget_scopes
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.guard_scope();

CREATE FUNCTION gateway_t09.guard_reservation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    mutable text[] := ARRAY['state','updated_at','dispatch_started_at','resolved_at',
        'observed_native_request_id','native_correlation','evidence_kind','evidence_ref',
        'settled_window_id','actual_usd'];
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state = 'held' AND NEW.native_correlation_written_xid IS NULL THEN
            IF NEW.native_correlation IS NOT NULL THEN
                NEW.native_correlation_written_xid := pg_current_xact_id();
            END IF;
            RETURN NEW;
        END IF;
    ELSIF TG_OP = 'UPDATE' THEN
        IF (to_jsonb(NEW) - mutable) = (to_jsonb(OLD) - mutable)
            AND (OLD.native_correlation IS NULL OR OLD.native_correlation = NEW.native_correlation)
            AND (OLD.native_correlation IS NULL OR NEW.native_correlation IS NOT NULL)
            AND (OLD.dispatch_started_at IS NULL OR
                OLD.dispatch_started_at IS NOT DISTINCT FROM NEW.dispatch_started_at)
            AND (OLD.observed_native_request_id IS NULL OR
                OLD.observed_native_request_id IS NOT DISTINCT FROM NEW.observed_native_request_id)
            AND NEW.updated_at >= OLD.updated_at
            AND (
                (NEW.state = OLD.state AND OLD.state IN ('held','dispatching','indeterminate'))
                OR (OLD.state = 'held' AND NEW.state = 'released')
                OR (OLD.state = 'held' AND NEW.state = 'dispatching'
                    AND OLD.native_correlation IS NOT NULL
                    AND OLD.native_correlation_written_xid <> pg_current_xact_id())
                OR (OLD.state = 'dispatching' AND NEW.state IN ('indeterminate','released','settled'))
                OR (OLD.state = 'indeterminate' AND NEW.state IN ('released','written_off','settled'))
                OR (OLD.state = 'written_off' AND NEW.state = 'settled')
                OR (OLD.state = 'released' AND OLD.evidence_kind = 'native_final_no_charge'
                    AND NEW.state = 'settled')
            ) THEN
            -- This is the top-level xid8 even when the mapping is written in a savepoint.
            -- A different transaction can only see the mapping after its writer commits.
            IF OLD.native_correlation IS NULL AND NEW.native_correlation IS NOT NULL THEN
                NEW.native_correlation_written_xid := pg_current_xact_id();
            END IF;
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION 'invalid reservation transition or immutable history' USING ERRCODE = '23514';
END $$;
CREATE TRIGGER guard_reservation BEFORE INSERT OR UPDATE OR DELETE ON gateway_t09.reservations
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.guard_reservation();

CREATE FUNCTION gateway_t09.guard_audit() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE phase text;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'immutable reservation audit' USING ERRCODE = '23514';
    END IF;
    SELECT state INTO phase FROM gateway_t09.reservations WHERE id = NEW.reservation_id FOR UPDATE;
    IF (TG_TABLE_NAME = 'reservation_release_audit'
            AND phase IN ('held','dispatching','indeterminate','released'))
        OR (TG_TABLE_NAME = 'reservation_writeoff_audit' AND phase IN ('indeterminate','written_off')) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'audit has no eligible reservation transition' USING ERRCODE = '23514';
END $$;
CREATE TRIGGER guard_release_audit BEFORE INSERT OR UPDATE OR DELETE ON gateway_t09.reservation_release_audit
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.guard_audit();
CREATE TRIGGER guard_writeoff_audit BEFORE INSERT OR UPDATE OR DELETE ON gateway_t09.reservation_writeoff_audit
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.guard_audit();

CREATE FUNCTION gateway_t09.guard_linked_attempt() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (TG_OP <> 'INSERT' AND OLD.reservation_id IS NOT NULL)
        OR (TG_OP = 'UPDATE' AND NEW.reservation_id IS NOT NULL) THEN
        RAISE EXCEPTION 'immutable canonical settlement ledger' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    IF NEW.reservation_id IS NOT NULL THEN
        PERFORM 1 FROM gateway_t09.reservations WHERE id = NEW.reservation_id FOR UPDATE;
        PERFORM pg_advisory_xact_lock(hashtextextended(NEW.native_request_id,26005));
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_linked_attempt BEFORE INSERT OR UPDATE OR DELETE ON gateway_t09.attempts
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.guard_linked_attempt();

CREATE FUNCTION gateway_t09.check_reservation_links(target uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    r gateway_t09.reservations%ROWTYPE;
    a gateway_t09.reservation_release_audit%ROWTYPE;
    w gateway_t09.reservation_writeoff_audit%ROWTYPE;
    l gateway_t09.attempts%ROWTYPE;
BEGIN
    IF target IS NULL THEN RETURN; END IF;
    SELECT * INTO STRICT r FROM gateway_t09.reservations WHERE id = target;
    SELECT * INTO a FROM gateway_t09.reservation_release_audit WHERE reservation_id = target;
    SELECT * INTO w FROM gateway_t09.reservation_writeoff_audit WHERE reservation_id = target;
    SELECT * INTO l FROM gateway_t09.attempts WHERE reservation_id = target;

    IF (r.state = 'released' AND a.reservation_id IS NULL)
        OR (r.state = 'written_off' AND w.reservation_id IS NULL)
        OR (a.reservation_id IS NOT NULL AND w.reservation_id IS NOT NULL)
        OR (a.reservation_id IS NOT NULL AND (
            r.state NOT IN ('released','settled')
            OR a.scope_id <> r.scope_id OR a.released_usd <> r.reserved_usd
            OR NOT EXISTS (SELECT FROM gateway_t09.budget_windows b WHERE b.id = a.accounted_window_id
                AND b.scope_id = r.scope_id AND a.released_at >= b.starts_at AND a.released_at < b.ends_at)
            OR (r.state = 'released' AND (a.released_at, a.release_kind, a.evidence_ref)
                IS DISTINCT FROM (r.resolved_at, r.evidence_kind, r.evidence_ref))
            OR (r.state = 'settled' AND (a.release_kind <> 'native_final_no_charge' OR a.released_at > r.resolved_at))
        ))
        OR (w.reservation_id IS NOT NULL AND (
            r.state NOT IN ('written_off','settled')
            OR w.scope_id <> r.scope_id OR w.written_off_usd <> r.reserved_usd
            OR NOT EXISTS (SELECT FROM gateway_t09.budget_windows b WHERE b.id = w.accounted_window_id
                AND b.scope_id = r.scope_id AND w.written_off_at >= b.starts_at AND w.written_off_at < b.ends_at)
            OR (r.state = 'written_off' AND w.written_off_at <> r.resolved_at)
            OR (r.state = 'settled' AND (w.accounted_window_id <> r.settled_window_id OR w.written_off_at > r.resolved_at))
        ))
        OR ((r.state = 'settled') <> (l.reservation_id IS NOT NULL))
        OR (l.reservation_id IS NOT NULL AND (
            l.run_id <> r.run_id OR l.routed_model <> r.deployment
            OR (r.observed_native_request_id IS NOT NULL AND l.native_request_id <> r.observed_native_request_id)
            OR ceil(l.cost_usd * 1e15) * 0.000000000000001 <> r.actual_usd
            OR EXISTS (SELECT FROM gateway_t09.budget_opening_receipts o WHERE o.native_request_id = l.native_request_id)
        )) THEN
        RAISE EXCEPTION 'inconsistent audit or canonical ledger for reservation %', target USING ERRCODE = '23514';
    END IF;
END $$;

CREATE FUNCTION gateway_t09.check_reservation_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME = 'reservations' THEN
        PERFORM gateway_t09.check_reservation_links(NEW.id);
        IF TG_OP = 'UPDATE' AND NEW.state = 'released' AND OLD.state <> 'released' AND NOT EXISTS (
            SELECT FROM gateway_t09.reservation_release_audit WHERE reservation_id=NEW.id
                AND (released_at,release_kind,evidence_ref) = (NEW.resolved_at,NEW.evidence_kind,NEW.evidence_ref)
        ) THEN
            RAISE EXCEPTION 'release audit differs from original transition' USING ERRCODE = '23514';
        END IF;
        IF TG_OP = 'UPDATE' AND NEW.state = 'written_off' AND OLD.state <> 'written_off' AND NOT EXISTS (
            SELECT FROM gateway_t09.reservation_writeoff_audit WHERE reservation_id=NEW.id
                AND written_off_at=NEW.resolved_at
        ) THEN
            RAISE EXCEPTION 'write-off audit differs from original transition' USING ERRCODE = '23514';
        END IF;
        IF TG_OP = 'UPDATE' AND NEW.state = 'settled' AND OLD.state <> 'settled' THEN
            IF OLD.state <> 'written_off' AND NOT EXISTS (
                SELECT FROM gateway_t09.budget_windows WHERE id=NEW.settled_window_id
                    AND NEW.resolved_at >= starts_at AND NEW.resolved_at < ends_at
            ) THEN
                RAISE EXCEPTION 'settlement requires its current accounting window' USING ERRCODE = '23514';
            END IF;
            IF (OLD.state = 'released' OR (
                NEW.actual_usd > NEW.reserved_usd AND (
                    NEW.admitted_window_id <> NEW.settled_window_id OR NOT EXISTS (
                        SELECT FROM gateway_t09.budget_windows WHERE id=NEW.settled_window_id
                            AND NEW.resolved_at >= starts_at AND NEW.resolved_at < ends_at
                    )
                )
            )) AND NOT EXISTS (SELECT FROM gateway_t09.budget_scopes s
                WHERE s.scope_id = NEW.scope_id AND s.admission_blocked) THEN
                RAISE EXCEPTION 'late exception requires durable scope admission block' USING ERRCODE = '23514';
            END IF;
            IF OLD.state NOT IN ('released','written_off') AND (
                EXISTS (SELECT FROM gateway_t09.reservation_release_audit WHERE reservation_id=NEW.id)
                OR EXISTS (SELECT FROM gateway_t09.reservation_writeoff_audit WHERE reservation_id=NEW.id)
            ) THEN
                RAISE EXCEPTION 'ordinary settlement cannot create a disposition audit' USING ERRCODE = '23514';
            END IF;
        END IF;
    ELSE
        IF TG_OP <> 'INSERT' THEN PERFORM gateway_t09.check_reservation_links(OLD.reservation_id); END IF;
        IF TG_OP <> 'DELETE' THEN PERFORM gateway_t09.check_reservation_links(NEW.reservation_id); END IF;
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER check_reservation_links
    AFTER INSERT OR UPDATE OR DELETE ON gateway_t09.reservations DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.check_reservation_event();
CREATE CONSTRAINT TRIGGER check_reservation_links
    AFTER INSERT OR UPDATE OR DELETE ON gateway_t09.reservation_release_audit DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.check_reservation_event();
CREATE CONSTRAINT TRIGGER check_reservation_links
    AFTER INSERT OR UPDATE OR DELETE ON gateway_t09.reservation_writeoff_audit DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.check_reservation_event();
CREATE CONSTRAINT TRIGGER check_reservation_links
    AFTER INSERT OR UPDATE OR DELETE ON gateway_t09.attempts DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.check_reservation_event();

CREATE FUNCTION gateway_t09.guard_opening_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(NEW.native_request_id,26005));
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.run_id IS NULL AND NEW.run_id IS NOT NULL
        AND (to_jsonb(OLD) - 'run_id') = (to_jsonb(NEW) - 'run_id') THEN RETURN NEW; END IF;
    RAISE EXCEPTION 'immutable opening receipt' USING ERRCODE = '23514';
END $$;
CREATE TRIGGER guard_opening_receipt BEFORE INSERT OR UPDATE OR DELETE ON gateway_t09.budget_opening_receipts
    FOR EACH ROW EXECUTE FUNCTION gateway_t09.guard_opening_receipt();

CREATE FUNCTION gateway_t09.check_opening_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE window_key uuid; run_key uuid;
BEGIN
    CASE TG_TABLE_NAME
    WHEN 'budget_windows' THEN window_key := NEW.id;
    WHEN 'budget_run_accounts' THEN run_key := NEW.run_id;
    ELSE
        window_key := NEW.window_id;
        run_key := NEW.run_id;
        IF EXISTS (SELECT FROM gateway_t09.attempts WHERE native_request_id=NEW.native_request_id
            AND reservation_id IS NOT NULL) THEN
            RAISE EXCEPTION 'opening receipt was already settled' USING ERRCODE = '23514';
        END IF;
    END CASE;
    IF EXISTS (SELECT FROM gateway_t09.budget_windows w WHERE w.id=window_key
        AND w.opening_spend_usd <> (SELECT coalesce(sum(accounted_usd),0)
            FROM gateway_t09.budget_opening_receipts WHERE window_id=w.id))
        OR EXISTS (SELECT FROM gateway_t09.budget_run_accounts r WHERE r.run_id=run_key
        AND r.opening_spend_usd <> (SELECT coalesce(sum(accounted_usd),0)
            FROM gateway_t09.budget_opening_receipts WHERE run_id=r.run_id)) THEN
        RAISE EXCEPTION 'opening snapshot does not match receipts' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER check_opening_snapshot AFTER INSERT OR UPDATE ON gateway_t09.budget_windows
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION gateway_t09.check_opening_snapshot();
CREATE CONSTRAINT TRIGGER check_opening_snapshot AFTER INSERT OR UPDATE ON gateway_t09.budget_run_accounts
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION gateway_t09.check_opening_snapshot();
CREATE CONSTRAINT TRIGGER check_opening_snapshot AFTER INSERT OR UPDATE ON gateway_t09.budget_opening_receipts
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION gateway_t09.check_opening_snapshot();
