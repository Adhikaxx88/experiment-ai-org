-- Minimal disposable fixture matching the columns and composite relationships
-- read from migrations 0003, 0006 and 0009. Not a production migration.
CREATE TABLE public.projects (id uuid PRIMARY KEY, name text NOT NULL UNIQUE);

CREATE TABLE public.iam_projects (
    project_id uuid PRIMARY KEY REFERENCES public.projects(id),
    tenant_id uuid NOT NULL
);

CREATE TABLE public.runs (
    id uuid PRIMARY KEY,
    project_id uuid REFERENCES public.projects(id),
    status text NOT NULL CHECK (status IN
        ('queued','running','succeeded','failed','cancelled','waiting_approval','stopping','needs_review')),
    UNIQUE (project_id,id)
);

CREATE TABLE public.cases (
    project_id uuid NOT NULL REFERENCES public.projects(id),
    run_id uuid NOT NULL UNIQUE,
    state_version integer NOT NULL CHECK (state_version > 0),
    FOREIGN KEY(project_id,run_id) REFERENCES public.runs(project_id,id)
);


INSERT INTO public.projects VALUES
    ('00000000-0000-0000-0000-000000000065', 'Simulation A'),
    ('00000000-0000-0000-0000-0000000000ca', 'Simulation B'),
    ('00000000-0000-0000-0000-00000000012f', 'Unregistered'),
    ('00000000-0000-0000-0000-000000000066', 'Simulation A2');

INSERT INTO public.iam_projects VALUES
    ('00000000-0000-0000-0000-000000000065', '00000000-0000-0000-0000-00000000000b'),
    ('00000000-0000-0000-0000-0000000000ca', '00000000-0000-0000-0000-000000000016'),
    ('00000000-0000-0000-0000-000000000066', '00000000-0000-0000-0000-00000000000b');

INSERT INTO public.runs VALUES
    ('00000000-0000-0000-0000-0000000003e9', '00000000-0000-0000-0000-000000000065', 'succeeded'),
    ('00000000-0000-0000-0000-0000000007d2', '00000000-0000-0000-0000-0000000000ca', 'waiting_approval'),
    ('00000000-0000-0000-0000-0000000003ea', '00000000-0000-0000-0000-000000000066', 'queued'),
    ('00000000-0000-0000-0000-0000000003eb', '00000000-0000-0000-0000-000000000065', 'queued');

INSERT INTO public.cases SELECT project_id, id, 3 FROM public.runs
 WHERE id <> '00000000-0000-0000-0000-0000000003eb';


CREATE ROLE nusa_fixture_reader LOGIN;

GRANT USAGE ON SCHEMA public TO nusa_fixture_reader;

GRANT SELECT ON public.projects, public.iam_projects, public.runs, public.cases TO nusa_fixture_reader;


