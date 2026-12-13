// Package registry resolves approved asset metadata from the canonical project
// and actor identities. This is a private Go boundary, never a public HTTP API.
package registry

import (
	"context"
	"database/sql"
	"errors"
	"slices"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
)

var ErrDenied = errors.New("registry scope denied")

// Catalog reuses the operator-pinned Codex alias catalog from T06. A DB
// registry entry does not grant access to a model absent from the gateway.
type Catalog struct { models map[string]string }

func NewCatalog(raw string) (Catalog, error) {
	m, err := providers.ParseRegistry(raw)
	if err != nil { return Catalog{}, ErrDenied }
	return Catalog{models:m}, nil
}
func (cat Catalog) Matches(alias, native string) bool {
	return alias != "" && native != "" && cat.models[alias] == native
}

type Scope struct { Tenant, Project c.UUID; Actor c.Key }
type Versions struct { Agent, Tool, Model, Resource int64 }
type Request struct {
	ActionID, GrantID c.UUID
	Versions Versions
	// QuotedAmountCents is obtained by the trusted caller, not the worker.
	QuotedAmountCents *int64
}
type Snapshot struct {
	Scope Scope
	ActionID, GrantID c.UUID
	Raw []byte `json:"-"`
	Action c.ActionRequest
	Case c.Case
	Task c.Task
	Owner, Role c.Key
	Versions Versions
	ModelAlias c.Key
	Risk c.Risk
	GrantExpires time.Time
}

// Query uses current (highest) versions, even when retired, and binds the
// grant to the exact persisted action, actor, run, task, and project.
// The delegated path is deliberately one hop: a child cannot delegate again.
const lookup = `SELECT q.payload,cs.payload,t.brief,a.owner_id,a.role,a.version,
    tool.version,m.version,resource.version,a.model_alias,m.native_model,tool.risk,g.expires_at,g.parent_id
FROM public.action_requests q
JOIN public.cases cs ON cs.project_id=q.project_id AND cs.run_id=q.run_id
JOIN public.run_events intent ON intent.action_id=q.id AND intent.project_id=q.project_id AND intent.run_id=q.run_id
    AND intent.kind='action.requested' AND intent.schema_version=1
    AND intent.intent_hash=sha256(convert_to(q.payload::text,'UTF8'))
JOIN public.runs r ON r.project_id=q.project_id AND r.id=q.run_id
JOIN public.subtasks t ON t.run_id=q.run_id AND t.id=q.task_id
JOIN public.iam_projects p ON p.project_id=q.project_id
JOIN public.identities i ON i.project_id=q.project_id AND i.actor=q.actor AND i.active
JOIN public.iam_agents a ON a.project_id=i.project_id AND a.actor=i.actor
JOIN public.iam_humans h ON h.project_id=a.project_id AND h.actor=a.owner_id AND h.active AND h.role IN ('owner','admin','approver')
JOIN public.identities ho ON ho.project_id=h.project_id AND ho.actor=h.actor AND ho.active
JOIN public.iam_models m ON m.project_id=a.project_id AND m.alias=a.model_alias AND m.version=a.model_version
JOIN public.iam_grants g ON g.project_id=q.project_id AND g.run_id=q.run_id AND g.actor=q.actor AND g.agent_version=a.version
JOIN public.iam_tools tool ON tool.project_id=g.project_id AND tool.tool_id=g.tool_id AND tool.version=g.tool_version
JOIN public.iam_resources resource ON resource.project_id=g.project_id AND resource.resource_id=g.resource_id AND resource.version=g.resource_version
WHERE p.tenant_id=$1 AND q.project_id=$2 AND q.actor=$3 AND q.id=$4 AND g.grant_id=$5
AND i.human_owner=a.owner_id AND cs.owner_id=a.owner_id AND a.approved AND m.approved AND m.provider='codex'
AND tool.approved AND resource.approved AND g.data_class=resource.data_class
AND q.payload->>'tool'=tool.tool_id AND q.payload->>'resource'=resource.resource_id
AND a.role=ANY(tool.roles) AND tool.capability=ANY(a.capabilities) AND tool.capability=ANY(m.capabilities)
AND g.revoked_at IS NULL AND g.expires_at>clock_timestamp()
AND (q.payload#>>'{args,amount_cents}')::numeric BETWEEN 0 AND g.max_cents
AND r.status='running' AND t.status IN ('queued','running')
AND NOT EXISTS (SELECT FROM public.subtask_dependencies dep JOIN public.subtasks prev ON prev.id=dep.depends_on_subtask_id
    WHERE dep.run_id=q.run_id AND dep.subtask_id=q.task_id AND prev.status<>'succeeded')
AND a.version=(SELECT max(v.version) FROM public.iam_agents v WHERE v.project_id=a.project_id AND v.actor=a.actor)
AND m.version=(SELECT max(v.version) FROM public.iam_models v WHERE v.project_id=m.project_id AND v.alias=m.alias)
AND tool.version=(SELECT max(v.version) FROM public.iam_tools v WHERE v.project_id=tool.project_id AND v.tool_id=tool.tool_id)
AND resource.version=(SELECT max(v.version) FROM public.iam_resources v WHERE v.project_id=resource.project_id AND v.resource_id=resource.resource_id)
AND (g.parent_id IS NULL OR EXISTS (
    SELECT FROM public.iam_grants pg
    JOIN public.identities pi ON pi.project_id=pg.project_id AND pi.actor=pg.actor AND pi.active
    JOIN public.iam_agents pa ON pa.project_id=pi.project_id AND pa.actor=pi.actor AND pa.version=pg.agent_version AND pa.approved
    JOIN public.iam_humans ph ON ph.project_id=pa.project_id AND ph.actor=pa.owner_id AND ph.active AND ph.role IN ('owner','admin','approver')
    JOIN public.identities pho ON pho.project_id=ph.project_id AND pho.actor=ph.actor AND pho.active
    JOIN public.iam_models pm ON pm.project_id=pa.project_id AND pm.alias=pa.model_alias AND pm.version=pa.model_version AND pm.approved
    WHERE pg.project_id=g.project_id AND pg.run_id=g.run_id AND pg.grant_id=g.parent_id
    AND pg.parent_id IS NULL AND pg.delegable AND NOT g.delegable AND pg.actor<>g.actor
    AND pi.human_owner=pa.owner_id AND pa.role=ANY(tool.roles) AND tool.capability=ANY(pa.capabilities) AND tool.capability=ANY(pm.capabilities)
    AND pa.version=(SELECT max(v.version) FROM public.iam_agents v WHERE v.project_id=pa.project_id AND v.actor=pa.actor)
    AND pm.version=(SELECT max(v.version) FROM public.iam_models v WHERE v.project_id=pm.project_id AND v.alias=pm.alias)
    AND pg.tool_id=g.tool_id AND pg.tool_version=g.tool_version AND pg.resource_id=g.resource_id AND pg.resource_version=g.resource_version
    AND pg.data_class=g.data_class AND pg.max_cents>=g.max_cents AND pg.expires_at>=g.expires_at
    AND pg.revoked_at IS NULL AND pg.expires_at>clock_timestamp()
))`

func (cat Catalog) Resolve(ctx context.Context, tx *sql.Tx, scope Scope, req Request) (Snapshot,error) {
	if tx==nil || req.QuotedAmountCents==nil || req.Versions.Agent<1 || req.Versions.Tool<1 ||
		req.Versions.Model<1 || req.Versions.Resource<1 { return Snapshot{},ErrDenied }
	var s Snapshot
	var cs, task []byte
	var native string
	var parent sql.NullString
	err:=tx.QueryRowContext(ctx,lookup,scope.Tenant,scope.Project,scope.Actor,req.ActionID,req.GrantID).
		Scan(&s.Raw,&cs,&task,&s.Owner,&s.Role,&s.Versions.Agent,&s.Versions.Tool,&s.Versions.Model,&s.Versions.Resource,&s.ModelAlias,&native,&s.Risk,&s.GrantExpires,&parent)
	if err!=nil { return Snapshot{},ErrDenied }
	s.Action,err=c.Decode[c.ActionRequest](s.Raw); if err!=nil { return Snapshot{},ErrDenied }
	s.Case,err=c.Decode[c.Case](cs); if err!=nil { return Snapshot{},ErrDenied }
	s.Task,err=c.Decode[c.Task](task); if err!=nil { return Snapshot{},ErrDenied }
	if s.Versions!=req.Versions || !cat.Matches(string(s.ModelAlias),native) ||
		s.Action.Actor!=scope.Actor || s.Case.Scope.Project!=scope.Project ||
		s.Task.TaskID!=s.Action.TaskID || s.Task.RunID!=s.Action.RunID ||
		!slices.Contains(s.Case.Scope.Resources,s.Action.Resource) ||
		s.Action.Args.AmountCents!=*req.QuotedAmountCents || s.Action.Args.AmountCents>s.Case.Limits.BusinessCents {
		return Snapshot{},ErrDenied
	}
	if parent.Valid {
		var alias,native string
		err=tx.QueryRowContext(ctx,`SELECT a.model_alias,m.native_model FROM public.iam_grants g
		JOIN public.iam_agents a ON a.project_id=g.project_id AND a.actor=g.actor AND a.version=g.agent_version
		JOIN public.iam_models m ON m.project_id=a.project_id AND m.alias=a.model_alias AND m.version=a.model_version
		WHERE g.project_id=$1 AND g.grant_id=$2`,scope.Project,parent.String).Scan(&alias,&native)
		if err!=nil||!cat.Matches(alias,native){return Snapshot{},ErrDenied}
	}
	// Bind task capability to the exact approved tool capability.
	var cap c.Key
	var risk c.Risk
	err=tx.QueryRowContext(ctx,`SELECT capability,risk FROM public.iam_tools
		WHERE project_id=$1 AND tool_id=$2 AND version=$3`,scope.Project,s.Action.Tool,s.Versions.Tool).Scan(&cap,&risk)
	if err!=nil || cap!=s.Task.Capability || risk!=s.Risk { return Snapshot{},ErrDenied }
	s.Scope,s.ActionID,s.GrantID=scope,req.ActionID,req.GrantID
	return s,nil
}

// Human uses the existing T04 session principal (project, actor and role)
// after session verification. No second password, browser token or login.
func Human(ctx context.Context, db *sql.DB, project c.UUID, actor c.Key, role string) (c.UUID,error) {
	var tenant c.UUID
	if db==nil {return "",ErrDenied}
	err:=db.QueryRowContext(ctx,`SELECT p.tenant_id FROM public.iam_projects p
	JOIN public.iam_humans h ON h.project_id=p.project_id AND h.active
	JOIN public.identities i ON i.project_id=h.project_id AND i.actor=h.actor AND i.active
	WHERE p.project_id=$1 AND h.actor=$2 AND h.role=$3`,project,actor,role).Scan(&tenant)
	if err!=nil{return "",ErrDenied};return tenant,nil
}
