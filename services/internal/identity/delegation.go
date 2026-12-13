package identity

import (
	"context"
	"database/sql"
	"errors"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

// Delegate creates a single-hop grant with the exact parent tool, resource,
// classification, project and run. Only a verified parent actor may delegate;
// the child cannot re-delegate. It never grants a policy or execution permit.
func (s Service) Delegate(ctx context.Context,assertion Secret,in Input,child c.Key,childVersion,maxCents int64,until time.Time)(c.UUID,error){
	r,e:=s.run(ctx,"delegate",assertion,in,func(ctx context.Context,tx *sql.Tx,cl Claims,snap registry.Snapshot)(result,error){
		if !keyFormat.MatchString(string(child))||child==cl.Subject||childVersion<1||maxCents<0||
			!until.Before(time.Unix(cl.ExpiresAt,0).Add(time.Nanosecond))||until.After(snap.GrantExpires){
			return result{},ErrDenied
		}
		var max int64;var now time.Time
		e:=tx.QueryRowContext(ctx,`SELECT max_cents,clock_timestamp() FROM public.iam_grants
		WHERE project_id=$1 AND run_id=$2 AND grant_id=$3 AND actor=$4 AND delegable
		AND parent_id IS NULL AND revoked_at IS NULL AND expires_at>clock_timestamp() FOR UPDATE`,
			cl.Project,snap.Action.RunID,snap.GrantID,cl.Subject).Scan(&max,&now)
		if errors.Is(e,sql.ErrNoRows){return result{},ErrDenied};if e!=nil{return result{},ErrUnavailable}
		if maxCents>max||!until.After(now){return result{},ErrDenied}
		var alias,native string
		e=tx.QueryRowContext(ctx,`SELECT a.model_alias,m.native_model FROM public.iam_agents a
		JOIN public.identities i ON i.project_id=a.project_id AND i.actor=a.actor AND i.active AND i.human_owner=a.owner_id
		JOIN public.iam_humans h ON h.project_id=a.project_id AND h.actor=a.owner_id AND h.active AND h.role IN ('owner','admin','approver')
		JOIN public.identities hi ON hi.project_id=h.project_id AND hi.actor=h.actor AND hi.active
		JOIN public.iam_models m ON m.project_id=a.project_id AND m.alias=a.model_alias AND m.version=a.model_version AND m.approved
		JOIN public.iam_grants g ON g.project_id=a.project_id AND g.grant_id=$4
		JOIN public.iam_tools t ON t.project_id=g.project_id AND t.tool_id=g.tool_id AND t.version=g.tool_version AND t.approved
		WHERE a.project_id=$1 AND a.actor=$2 AND a.version=$3 AND a.approved
		AND a.role=ANY(t.roles) AND t.capability=ANY(a.capabilities) AND t.capability=ANY(m.capabilities)
		AND a.version=(SELECT max(v.version) FROM public.iam_agents v WHERE v.project_id=a.project_id AND v.actor=a.actor)
		AND m.version=(SELECT max(v.version) FROM public.iam_models v WHERE v.project_id=m.project_id AND v.alias=m.alias)`,
			cl.Project,child,childVersion,snap.GrantID).Scan(&alias,&native)
		if errors.Is(e,sql.ErrNoRows){return result{},ErrDenied};if e!=nil{return result{},ErrUnavailable}
		if !s.Catalog.Matches(alias,native){return result{},ErrDenied}
		var id c.UUID
		e=tx.QueryRowContext(ctx,`INSERT INTO public.iam_grants(project_id,run_id,actor,agent_version,tool_id,tool_version,
			resource_id,resource_version,data_class,max_cents,delegable,parent_id,expires_at)
		SELECT project_id,run_id,$2,$3,tool_id,tool_version,resource_id,resource_version,data_class,$4,false,grant_id,$5
		FROM public.iam_grants WHERE grant_id=$1 RETURNING grant_id`,snap.GrantID,child,childVersion,maxCents,until).Scan(&id)
		if e!=nil{return result{},ErrUnavailable};return result{grantID:id},nil
	})
	return r.grantID,e
}
