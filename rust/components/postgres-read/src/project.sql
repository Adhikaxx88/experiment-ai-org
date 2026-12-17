SELECT p.id, p.name
FROM public.projects p
JOIN public.iam_projects i ON i.project_id = p.id
WHERE i.tenant_id = $1 AND p.id = $2
