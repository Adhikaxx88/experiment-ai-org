CREATE TABLE projects (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL CONSTRAINT uq_projects_name UNIQUE,
    repo_path TEXT NOT NULL,
    default_branch VARCHAR(64) NOT NULL DEFAULT 'main',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE runs
    ADD COLUMN project_id UUID CONSTRAINT fk_runs_project
        REFERENCES projects (id) ON DELETE NO ACTION,
    ADD COLUMN parent_run_id UUID CONSTRAINT fk_runs_parent_run
        REFERENCES runs (id) ON DELETE SET NULL,
    ADD COLUMN parent_subtask_id UUID CONSTRAINT fk_runs_parent_subtask
        REFERENCES subtasks (id) ON DELETE SET NULL,
    ADD COLUMN langsmith_trace_id TEXT,
    ADD COLUMN total_input_tokens BIGINT,
    ADD COLUMN total_output_tokens BIGINT,
    ADD COLUMN total_cost_usd NUMERIC(12, 6),
    ADD COLUMN output_shown_at TIMESTAMPTZ,
    ADD COLUMN output_merged_at TIMESTAMPTZ,
    ADD COLUMN output_kb_saved_at TIMESTAMPTZ;

CREATE INDEX ix_runs_project_id ON runs (project_id);
CREATE INDEX ix_runs_parent_run_id ON runs (parent_run_id);

ALTER TABLE subtask_attempts
    ADD COLUMN model TEXT,
    ADD COLUMN input_tokens BIGINT,
    ADD COLUMN output_tokens BIGINT,
    ADD COLUMN cost_usd NUMERIC(12, 6),
    ADD COLUMN langsmith_run_id TEXT;
