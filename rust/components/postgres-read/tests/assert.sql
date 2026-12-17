
SET ROLE nusa_fixture_reader;

BEGIN READ ONLY;

DO $do$
DECLARE
    tenant_a uuid := '00000000-0000-0000-0000-00000000000b';
    tenant_b uuid := '00000000-0000-0000-0000-000000000016';
    project_a uuid := '00000000-0000-0000-0000-000000000065';
    project_b uuid := '00000000-0000-0000-0000-0000000000ca';
    unregistered uuid := '00000000-0000-0000-0000-00000000012f';
    run_a uuid := '00000000-0000-0000-0000-0000000003e9';
    run_b uuid := '00000000-0000-0000-0000-0000000007d2';
    same_tenant_run uuid := '00000000-0000-0000-0000-0000000003ea';
    legacy_run uuid := '00000000-0000-0000-0000-0000000003eb';
BEGIN
    IF current_user <> 'nusa_fixture_reader' OR current_setting('transaction_read_only') <> 'on'
        OR has_table_privilege('public.runs', 'UPDATE,INSERT,DELETE')
        OR has_table_privilege('public.projects', 'UPDATE,INSERT,DELETE')
        OR has_table_privilege('public.cases', 'UPDATE,INSERT,DELETE')
        OR has_table_privilege('public.iam_projects', 'UPDATE,INSERT,DELETE') THEN
        RAISE EXCEPTION 'reader is not select-only';
    END IF;
    IF (SELECT name FROM public.read_project(tenant_a,project_a)) IS DISTINCT FROM 'Simulation A'
        OR (SELECT name FROM public.read_project(tenant_b,project_b)) IS DISTINCT FROM 'Simulation B'
        OR EXISTS (SELECT FROM public.read_project(tenant_b,project_a))
        OR EXISTS (SELECT FROM public.read_project(tenant_a,unregistered)) THEN
        RAISE EXCEPTION 'project scope failed';
    END IF;
    IF (SELECT status FROM public.read_run(tenant_a,project_a,run_a)) IS DISTINCT FROM 'succeeded'
        OR (SELECT state_version FROM public.read_run(tenant_a,project_a,run_a)) IS DISTINCT FROM 3
        OR (SELECT status FROM public.read_run(tenant_b,project_b,run_b)) IS DISTINCT FROM 'waiting_approval'
        OR EXISTS (SELECT FROM public.read_run(tenant_b,project_a,run_a))
        OR EXISTS (SELECT FROM public.read_run(tenant_a,project_a,run_b))
        OR EXISTS (SELECT FROM public.read_run(tenant_a,project_a,same_tenant_run))
        OR EXISTS (SELECT FROM public.read_run(tenant_a,project_a,legacy_run))
        OR EXISTS (SELECT FROM public.read_run(tenant_a,project_a,'00000000-0000-0000-0000-000000000000')) THEN
        RAISE EXCEPTION 'run scope or row projection failed';
    END IF;
END $do$;

SELECT 'nusa_pg_scope_ok';

ROLLBACK;


