CREATE TABLE subtasks (
    id UUID PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    brief JSONB NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'queued',
    result JSONB,
    branch_name TEXT,
    commit_sha VARCHAR(64),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    started_at TIMESTAMP WITH TIME ZONE,
    finished_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT uq_subtasks_run_id_id UNIQUE (run_id, id),
    CONSTRAINT ck_subtasks_brief_object CHECK (jsonb_typeof(brief) = 'object'),
    CONSTRAINT ck_subtasks_status CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled'))
);

CREATE TABLE subtask_dependencies (
    run_id UUID NOT NULL,
    subtask_id UUID NOT NULL,
    depends_on_subtask_id UUID NOT NULL,
    PRIMARY KEY (subtask_id, depends_on_subtask_id),
    CONSTRAINT fk_subtask_dependencies_subtask
        FOREIGN KEY (run_id, subtask_id) REFERENCES subtasks (run_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_subtask_dependencies_prerequisite
        FOREIGN KEY (run_id, depends_on_subtask_id) REFERENCES subtasks (run_id, id) ON DELETE CASCADE,
    CONSTRAINT ck_subtask_dependencies_no_self CHECK (subtask_id <> depends_on_subtask_id)
);

CREATE INDEX ix_subtask_dependencies_prerequisite ON subtask_dependencies (depends_on_subtask_id);

CREATE TABLE subtask_attempts (
    id UUID PRIMARY KEY,
    subtask_id UUID NOT NULL REFERENCES subtasks (id) ON DELETE CASCADE,
    attempt_no INTEGER NOT NULL,
    tier VARCHAR(8) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'running',
    evaluation JSONB,
    error TEXT,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    finished_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT uq_subtask_attempts_number UNIQUE (subtask_id, attempt_no),
    CONSTRAINT ck_subtask_attempts_number CHECK (attempt_no > 0),
    CONSTRAINT ck_subtask_attempts_tier CHECK (tier IN ('small', 'medium', 'large')),
    CONSTRAINT ck_subtask_attempts_status CHECK (status IN ('running', 'succeeded', 'failed', 'cancelled'))
);
