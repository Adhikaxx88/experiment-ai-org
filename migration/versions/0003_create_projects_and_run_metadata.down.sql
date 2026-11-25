ALTER TABLE subtask_attempts
    DROP COLUMN langsmith_run_id,
    DROP COLUMN cost_usd,
    DROP COLUMN output_tokens,
    DROP COLUMN input_tokens,
    DROP COLUMN model;

DROP INDEX ix_runs_parent_run_id;
DROP INDEX ix_runs_project_id;

ALTER TABLE runs
    DROP COLUMN output_kb_saved_at,
    DROP COLUMN output_merged_at,
    DROP COLUMN output_shown_at,
    DROP COLUMN total_cost_usd,
    DROP COLUMN total_output_tokens,
    DROP COLUMN total_input_tokens,
    DROP COLUMN langsmith_trace_id,
    DROP COLUMN parent_subtask_id,
    DROP COLUMN parent_run_id,
    DROP COLUMN project_id;

DROP TABLE projects;
