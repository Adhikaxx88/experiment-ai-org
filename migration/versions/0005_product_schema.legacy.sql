CREATE TABLE public.kb_runs (
    project text NOT NULL, id uuid NOT NULL, task text NOT NULL,
    summary text NOT NULL, files text[] NOT NULL, passed boolean NOT NULL,
    cost numeric NOT NULL, trace_ids uuid[] NOT NULL, PRIMARY KEY (project, id)
);
CREATE TABLE public.kb_chunks (
    project text NOT NULL, id uuid NOT NULL, body text NOT NULL,
    run_id uuid, embedding public_vector(3) NOT NULL, PRIMARY KEY (project, id),
    FOREIGN KEY (project, run_id) REFERENCES public.kb_runs(project, id)
);
CREATE TABLE public.web_runtime_results (
    project text NOT NULL, id uuid NOT NULL, view jsonb NOT NULL,
    PRIMARY KEY (project, id), FOREIGN KEY (project, id) REFERENCES public.kb_runs(project, id)
);
CREATE TABLE gateway_t09.runs (
    id uuid PRIMARY KEY, opening_spend numeric NOT NULL
);
CREATE TABLE gateway_t09.attempts (
    id uuid PRIMARY KEY, run_id uuid NOT NULL REFERENCES gateway_t09.runs(id),
    subtask_id uuid NOT NULL, native_request_id text UNIQUE, routed_model text,
    tier text NOT NULL, attempt_no integer NOT NULL, cost_usd numeric NOT NULL,
    input_tokens integer NOT NULL, output_tokens integer NOT NULL, total_tokens integer NOT NULL
);
CREATE TABLE gateway_t09.coordinator_links (
    ledger_id uuid PRIMARY KEY REFERENCES gateway_t09.attempts(id),
    logical_attempt_id uuid NOT NULL, role text NOT NULL,
    evaluator_attempt integer, response_status text NOT NULL
);
