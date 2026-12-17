SELECT r.project_id, r.id, r.status, c.state_version
FROM public.runs r
JOIN public.iam_projects i ON i.project_id = r.project_id
JOIN public.cases c ON (c.project_id, c.run_id) = (r.project_id, r.id)
WHERE i.tenant_id = $1 AND r.project_id = $2 AND r.id = $3
