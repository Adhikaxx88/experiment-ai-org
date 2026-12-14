-- Only trusted operators create immutable inputs. A new quote needs new references.
CREATE TABLE public.broker_adapters (
    project_id uuid NOT NULL, tool text NOT NULL, version bigint NOT NULL,
    operation text NOT NULL CHECK (operation IN ('order.create','model.generate','kb.read')),
    PRIMARY KEY(project_id,tool,version),
    FOREIGN KEY(project_id,tool,version) REFERENCES public.iam_tools(project_id,tool_id,version)
);
CREATE TABLE public.broker_inputs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL, run_id uuid NOT NULL,
    tool text NOT NULL, resource text NOT NULL, refs text[] NOT NULL,
    operation text NOT NULL CHECK (operation IN ('order.create','model.generate','kb.read')),
    quantity integer NOT NULL DEFAULT 0 CHECK (quantity BETWEEN 0 AND 1000000),
    unit_cents integer NOT NULL DEFAULT 0 CHECK (unit_cents BETWEEN 0 AND 1000000000),
    item text NOT NULL DEFAULT '', color text NOT NULL DEFAULT '',
    content text NOT NULL DEFAULT '' CHECK (octet_length(content) <= 65536),
    expires_at timestamptz NOT NULL,
    FOREIGN KEY(project_id,run_id) REFERENCES public.cases(project_id,run_id),
    UNIQUE(project_id,run_id,tool,resource,refs),
    CHECK (cardinality(refs) BETWEEN 1 AND 128 AND array_position(refs,NULL) IS NULL),
    CHECK ((operation='order.create' AND quantity>0 AND item<>'' AND color<>'' AND content='')
        OR (operation<>'order.create' AND quantity=0 AND unit_cents=0 AND item='' AND color='' AND content<>''))
);
CREATE FUNCTION public.broker_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'immutable broker record'; END $$;
CREATE TRIGGER immutable_broker_adapter BEFORE UPDATE OR DELETE ON public.broker_adapters
    FOR EACH ROW EXECUTE FUNCTION public.broker_immutable();
CREATE TRIGGER immutable_broker_input BEFORE UPDATE OR DELETE ON public.broker_inputs
    FOR EACH ROW EXECUTE FUNCTION public.broker_immutable();

CREATE TABLE public.broker_dispatch (
    action_id uuid PRIMARY KEY, project_id uuid NOT NULL, run_id uuid NOT NULL,
    input_id uuid NOT NULL REFERENCES public.broker_inputs(id),
    amount_cents bigint NOT NULL CHECK (amount_cents>=0),
    receipt_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    external_ref text,
    model_alias text NOT NULL,
    state text NOT NULL CHECK (state IN ('STARTED','COMPLETED','NEEDS_REVIEW','QUOTA_EXHAUSTED')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY(project_id,run_id,action_id) REFERENCES public.action_requests(project_id,run_id,id)
);
CREATE INDEX broker_run_budget ON public.broker_dispatch(project_id,run_id);
CREATE TABLE public.broker_revocations (
    action_id uuid PRIMARY KEY REFERENCES public.approvals(action_id),
    actor text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER immutable_broker_revocation BEFORE UPDATE OR DELETE ON public.broker_revocations
    FOR EACH ROW EXECUTE FUNCTION public.broker_immutable();

CREATE TABLE public.broker_simulated_orders (
    order_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    action_id uuid NOT NULL UNIQUE REFERENCES public.broker_dispatch(action_id),
    quantity integer NOT NULL, amount_cents bigint NOT NULL, item text NOT NULL, color text NOT NULL
);
