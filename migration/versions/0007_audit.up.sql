-- v0 rows from 0006 are preserved, never presented as verified history.
ALTER TABLE public.run_events
    ADD COLUMN schema_version smallint NOT NULL DEFAULT 0,
    ADD COLUMN trace_id text,
    ADD COLUMN task_id uuid,
    ADD COLUMN action_id uuid,
    ADD COLUMN agent_id text,
    ADD COLUMN status text,
    ADD COLUMN policy_version text,
    ADD COLUMN approval_hash bytea,
    ADD COLUMN intent_hash bytea,
    ADD COLUMN tool text,
    ADD COLUMN resource text,
    ADD COLUMN receipt_ref uuid,
    ADD FOREIGN KEY(project_id,run_id,action_id) REFERENCES public.action_requests(project_id,run_id,id),
    ADD FOREIGN KEY(run_id,task_id) REFERENCES public.subtasks(run_id,id);

ALTER TABLE public.run_events ALTER COLUMN schema_version SET DEFAULT 1,
    ADD CONSTRAINT audit_shape CHECK ((
        schema_version=1 AND trace_id ~ '^[0-9a-f]{32}$' AND trace_id<>repeat('0',32)
        AND (action_id IS NULL)=(kind='run.created')
        AND (action_id IS NULL OR (task_id IS NOT NULL AND agent_id IS NOT NULL
             AND tool IS NOT NULL AND resource IS NOT NULL AND octet_length(intent_hash)=32))
        AND (kind IN ('run.created','action.requested') OR policy_version IS NOT NULL)
        AND (kind NOT IN ('receipt.recorded','outcome.recorded') OR receipt_ref IS NOT NULL)
        AND (approval_hash IS NULL OR octet_length(approval_hash)=32)
        AND ((kind='run.created' AND status='QUEUED')
          OR (kind='action.requested' AND status='INTENT')
          OR (kind='decision.recorded' AND status IN ('ALLOW','DENY','REQUIRE_APPROVAL'))
          OR (kind='approval.resolved' AND status IN ('APPROVED','DENIED','EXPIRED'))
          OR (kind='execution.started' AND status='STARTED')
          OR (kind='receipt.recorded' AND status IN ('ACK','ERROR','UNKNOWN'))
          OR (kind='outcome.recorded' AND status IN ('VERIFIED','MISMATCH','UNKNOWN','EVALUATOR_ERROR')))
    ) IS TRUE) NOT VALID;
CREATE UNIQUE INDEX audit_once ON public.run_events(run_id,action_id,kind)
    NULLS NOT DISTINCT WHERE schema_version=1;

-- Only the case owner or an explicit project auditor may read the snapshot.
CREATE TABLE public.evidence_readers (
    project_id uuid NOT NULL REFERENCES public.projects,
    actor text NOT NULL CHECK(actor<>''),
    PRIMARY KEY(project_id,actor)
);

CREATE FUNCTION public.immutable_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'evidence is append-only';
END $$;
CREATE TRIGGER freeze_events BEFORE UPDATE OR DELETE OR TRUNCATE ON public.run_events
    FOR EACH STATEMENT EXECUTE FUNCTION public.immutable_evidence();
CREATE TRIGGER freeze_receipts BEFORE UPDATE OR DELETE OR TRUNCATE ON public.receipts
    FOR EACH STATEMENT EXECUTE FUNCTION public.immutable_evidence();
CREATE TRIGGER freeze_refs BEFORE UPDATE OR DELETE OR TRUNCATE ON public.evidence_refs
    FOR EACH STATEMENT EXECUTE FUNCTION public.immutable_evidence();

-- Preserve ordinary operation labels, pseudonymize unusual/credential-like IDs.
-- Never project free text, payloads, tool arguments or headers into evidence.
CREATE FUNCTION public.audit_label(label text) RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$
 SELECT CASE WHEN label ~ '^[a-zA-Z][a-zA-Z0-9_.-]{0,23}$'
             AND label !~* '(secret|token|password|bearer|key|^sk-|^gh[pousr]_|^akia)'
        THEN label ELSE 'sha256:' || encode(sha256(convert_to(label,'UTF8')),'hex') END
$$;

-- The run lock also serializes writers from different processes. Sequence
-- allocation rolls back with the event. No read/claim of the delivery queue.
CREATE FUNCTION public.record_audit(p uuid, r uuid, a uuid, k text, s text,
    event uuid DEFAULT gen_random_uuid(), receipt uuid DEFAULT NULL)
RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE
    trace text;
    req public.action_requests;
    policy text;
    binding bytea;
    n bigint;
BEGIN
    PERFORM 1 FROM public.cases WHERE project_id=p AND run_id=r FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'invalid evidence scope'; END IF;
    SELECT coalesce(max(seq),0)+1 INTO n FROM public.run_events WHERE run_id=r;
    IF k='run.created' THEN
        trace := coalesce(nullif(current_setting('nusa.trace_id',true),''),replace(gen_random_uuid()::text,'-',''));
    ELSE
        SELECT trace_id INTO STRICT trace FROM public.run_events
            WHERE run_id=r AND project_id=p AND kind='run.created' AND schema_version=1;
        SELECT * INTO STRICT req FROM public.action_requests WHERE project_id=p AND run_id=r AND id=a;
        SELECT policy_version INTO policy FROM public.action_decisions WHERE action_id=a;
        SELECT binding_hash INTO binding FROM public.approvals WHERE action_id=a;
    END IF;
    INSERT INTO public.run_events(project_id,run_id,seq,event_id,kind,recorded_at,
        trace_id,task_id,action_id,agent_id,status,policy_version,approval_hash,intent_hash,tool,resource,receipt_ref)
    VALUES(p,r,n,event,k,clock_timestamp(),trace,req.task_id,a,public.audit_label(req.actor),s,
        public.audit_label(policy),binding,sha256(convert_to(req.payload::text,'UTF8')),
        public.audit_label(req.payload->>'tool'),public.audit_label(req.payload->>'resource'),receipt);
    RETURN event;
END $$;

CREATE FUNCTION public.capture_outbox() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE state text;
BEGIN
    CASE NEW.kind
        WHEN 'run.created' THEN state := 'QUEUED';
        WHEN 'action.requested' THEN state := 'INTENT';
        WHEN 'decision.recorded' THEN
            SELECT verdict INTO STRICT state FROM public.action_decisions WHERE action_id=NEW.action_id;
    END CASE;
    PERFORM public.record_audit(NEW.project_id,NEW.run_id,NEW.action_id,NEW.kind,state,NEW.id);
    RETURN NEW;
END $$;
CREATE TRIGGER audit_outbox AFTER INSERT ON public.outbox
    FOR EACH ROW EXECUTE FUNCTION public.capture_outbox();

-- Approval authority remains outside the evidence writer.
CREATE FUNCTION public.capture_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status <> 'HOLD' OR NEW.status='HOLD' OR
       (to_jsonb(NEW)-'status') <> (to_jsonb(OLD)-'status') OR
       (NEW.status='APPROVED' AND NEW.expires_at<=clock_timestamp()) THEN
        RAISE EXCEPTION 'invalid approval transition';
    END IF;
    PERFORM public.record_audit(NEW.project_id,NEW.run_id,NEW.action_id,'approval.resolved',NEW.status);
    RETURN NEW;
END $$;
CREATE TRIGGER audit_approval AFTER UPDATE ON public.approvals
    FOR EACH ROW EXECUTE FUNCTION public.capture_approval();
