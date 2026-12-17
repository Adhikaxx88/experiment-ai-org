package evidence

// VerifiedDispatchReceipt correlates the receipt and verified outcome with
// broker_dispatch alias d. The caller must independently scope d, authorize
// the read and validate the dispatch state. This predicate does not read files.
const VerifiedDispatchReceipt = `EXISTS (
 SELECT FROM public.receipts r JOIN public.run_events e USING(project_id,run_id,action_id)
 WHERE r.project_id=d.project_id AND r.run_id=d.run_id AND r.action_id=d.action_id
 AND r.receipt_ref=d.receipt_id::text AND e.receipt_ref=d.receipt_id
 AND e.schema_version=1 AND e.kind='outcome.recorded' AND e.status='VERIFIED'
)`
