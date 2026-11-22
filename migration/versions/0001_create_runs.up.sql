CREATE TABLE runs (
    id UUID PRIMARY KEY,
    goal TEXT NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'queued',
    mode VARCHAR(8),
    current_stage VARCHAR(64),
    result JSONB,
    error TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    started_at TIMESTAMP WITH TIME ZONE,
    finished_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT ck_runs_status CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    CONSTRAINT ck_runs_mode CHECK (mode IN ('single', 'multi'))
);
