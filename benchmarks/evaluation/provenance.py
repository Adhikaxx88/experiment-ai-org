"""Resolve scoped Broker receipts to retained Evidence Store outcome references."""
from uuid import UUID


def receipt_provenance(db, project, run, receipts):
    requested = {str(UUID(str(receipt))) for receipt in receipts}
    if not requested:
        return []
    rows = db.execute("""
        SELECT r.receipt_ref,d.action_id,e.event_id,f.artifact_id,encode(f.checksum,'hex')
        FROM public.receipts r JOIN public.broker_dispatch d USING(project_id,run_id,action_id)
        JOIN public.run_events e USING(project_id,run_id,action_id)
        JOIN public.evidence_refs f USING(project_id,run_id,event_id)
        WHERE r.project_id=%s AND r.run_id=%s AND r.receipt_ref=ANY(%s::text[])
          AND d.state='COMPLETED' AND d.receipt_id::text=r.receipt_ref
          AND e.schema_version=1 AND e.kind='outcome.recorded' AND e.status='VERIFIED'
          AND e.receipt_ref::text=r.receipt_ref AND f.retention_until>clock_timestamp()
        ORDER BY r.receipt_ref""",(project,run,sorted(requested))).fetchall()
    if len(rows) != len(requested) or {row[0] for row in rows} != requested:
        return []
    return [dict(receipt=receipt,action=str(action),event=str(event),artifact=str(artifact),
                 sha256=digest) for receipt,action,event,artifact,digest in rows]
