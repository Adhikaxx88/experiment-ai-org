CREATE TABLE merge_batches (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL CONSTRAINT fk_merge_batches_project
        REFERENCES projects (id) ON DELETE NO ACTION,
    parent_batch_id UUID CONSTRAINT fk_merge_batches_parent
        REFERENCES merge_batches (id) ON DELETE NO ACTION,
    status VARCHAR(16) NOT NULL DEFAULT 'queued',
    test_result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    CONSTRAINT ck_merge_batches_status CHECK (status IN ('queued', 'testing', 'passed', 'failed', 'split'))
);

CREATE TABLE merge_batch_items (
    batch_id UUID CONSTRAINT fk_merge_batch_items_batch
        REFERENCES merge_batches (id) ON DELETE CASCADE,
    subtask_id UUID CONSTRAINT fk_merge_batch_items_subtask
        REFERENCES subtasks (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'queued',
    PRIMARY KEY (batch_id, subtask_id),
    CONSTRAINT ck_merge_batch_items_status CHECK (status IN ('queued', 'merged', 'broken'))
);

CREATE INDEX ix_merge_batch_items_subtask_id ON merge_batch_items (subtask_id);
