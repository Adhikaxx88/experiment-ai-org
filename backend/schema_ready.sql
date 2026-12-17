SELECT (SELECT array_agg(version_num) FROM public.alembic_version) = ARRAY['0027']::varchar[]
  AND (SELECT count(*) FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace
       WHERE e.extname IN ('vector','btree_gist') AND n.nspname='public') = 2
  AND NOT EXISTS (
      SELECT FROM unnest(ARRAY[
          'public.offline_activations','public.kb_embedding_profiles','public.kb_embedding_vectors','public.cases','public.identities','public.policy_versions','public.action_requests',
          'public.action_decisions','public.approvals','public.run_leases','public.receipts',
          'public.run_events','public.evidence_refs','public.benchmark_runs','public.run_quota_holds',
          'public.outbox','public.runs','public.projects','public.subtasks','public.kb_runs',
          'public.kb_chunks','public.web_runtime_results','gateway_t09.runs',
          'gateway_t09.attempts','gateway_t09.coordinator_links','gateway_t09.budget_scopes',
          'gateway_t09.budget_windows','gateway_t09.budget_run_accounts',
          'gateway_t09.budget_opening_receipts','gateway_t09.reservations',
          'gateway_t09.reservation_release_audit','gateway_t09.reservation_writeoff_audit',
          'gateway_t09.call_quota_runs','gateway_t09.call_quota_agents',
          'gateway_t09.call_quota_reservations','gateway_t09.call_quota_events',
          'public.iam_projects','public.iam_humans','public.iam_agents','public.iam_models',
          'public.iam_tools','public.iam_resources','public.iam_keys','public.iam_revocations',
          'public.iam_grants','public.iam_credentials','public.iam_events'
      ]) AS required(name) WHERE to_regclass(required.name) IS NULL
  )
  AND EXISTS (SELECT FROM pg_attribute WHERE attrelid=to_regclass('public.kb_chunks')
      AND attname='embedding' AND atttypid=to_regtype('public.vector') AND atttypmod=3 AND NOT attisdropped)
  AND (SELECT count(*) FROM pg_trigger WHERE tgname='check_reservation_links'
      AND tgdeferrable AND tginitdeferred AND tgenabled='O'
      AND tgrelid IN (to_regclass('gateway_t09.reservations'),to_regclass('gateway_t09.attempts'),
          to_regclass('gateway_t09.reservation_release_audit'),
          to_regclass('gateway_t09.reservation_writeoff_audit'))) = 4
  AND to_regclass('public.evidence_readers') IS NOT NULL
  AND (SELECT count(*) FROM pg_trigger
       WHERE (tgrelid,tgname) IN (
         (to_regclass('public.outbox'),'audit_outbox'),
         (to_regclass('public.approvals'),'audit_approval'),
         (to_regclass('public.run_events'),'freeze_events'),
         (to_regclass('public.receipts'),'freeze_receipts'),
         (to_regclass('public.evidence_refs'),'freeze_refs')) AND tgenabled='O') = 5
  AND (SELECT count(*) FROM pg_trigger
       WHERE (tgrelid,tgname) IN (
         (to_regclass('gateway_t09.call_quota_runs'),'freeze_call_quota_runs'),
         (to_regclass('gateway_t09.call_quota_agents'),'freeze_call_quota_agents'),
         (to_regclass('gateway_t09.call_quota_events'),'freeze_call_quota_events'),
         (to_regclass('gateway_t09.call_quota_reservations'),'guard_call_quota'),
         (to_regclass('gateway_t09.call_quota_reservations'),'no_truncate_call_quota'),
         (to_regclass('gateway_t09.call_quota_reservations'),'audit_call_quota')) AND tgenabled='O') = 6

  AND (SELECT count(*) FROM pg_trigger WHERE tgname='freeze_iam' AND tgenabled='O'
       AND tgrelid IN (to_regclass('public.iam_projects'),to_regclass('public.iam_agents'),
          to_regclass('public.iam_models'),to_regclass('public.iam_tools'),to_regclass('public.iam_resources'),
          to_regclass('public.iam_keys'),to_regclass('public.iam_revocations'),to_regclass('public.iam_events'))) = 8
  AND (SELECT count(*) FROM pg_trigger WHERE tgenabled='O'
       AND (tgrelid,tgname) IN (
           (to_regclass('public.iam_grants'),'guard_iam_grants'),
           (to_regclass('public.iam_credentials'),'guard_iam_credentials'),
           (to_regclass('public.iam_grants'),'freeze_iam_grants'),
           (to_regclass('public.iam_credentials'),'freeze_iam_credentials'))) = 4
    AND to_regclass('public.broker_inputs') IS NOT NULL
    AND to_regclass('public.broker_dispatch') IS NOT NULL
    AND to_regclass('public.broker_revocations') IS NOT NULL
    AND to_regclass('public.broker_simulated_orders') IS NOT NULL
 AND to_regclass('public.crm_transactions') IS NOT NULL

