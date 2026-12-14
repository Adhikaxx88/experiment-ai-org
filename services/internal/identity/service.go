package identity

import (
	"context"
 "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/governance"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"reflect"
	"regexp"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/policy"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/telemetry"
)

type Service struct {
	DB *sql.DB
	Catalog registry.Catalog
	// Policy is the independently pinned approved T08 engine, never input
	// supplied by the worker. No credential can be issued if it is missing.
	Policy *policy.Engine
}
type Input struct {
	registry.Request
	// Supplied by the trusted future Broker from the business reservation,
	// not a field of the worker request. T09 does not reserve business funds.
	RemainingBusinessCents *int64
}
type result struct {
	snapshot registry.Snapshot
	secret Secret
	grantID c.UUID
}
type operation func(context.Context,*sql.Tx,Claims,registry.Snapshot)(result,error)
var traceFormat=regexp.MustCompile("^[a-f0-9]{32}$")
func audit(ctx context.Context,tx *sql.Tx, kind,reason string, cl Claims, action c.UUID, versions registry.Versions) error {
	trace:=telemetry.ID(ctx)
	if !traceFormat.MatchString(trace){trace=telemetry.ID(telemetry.FromParent(ctx,""))}
	var project,actor,id string
	if uuid(cl.Project)&&keyFormat.MatchString(string(cl.Subject))&&uuid(action){
		project,actor,id=string(cl.Project),string(cl.Subject),string(action)
	}
	// A valid authenticated actor can have its own action identified. An
	// invalid token, cross-project or unknown action records only a generic
	// denial. No supplied labels, token material, args or SQL errors are logged.
	_,e:=tx.ExecContext(ctx,`WITH matched AS (
		SELECT q.project_id,q.run_id,q.id,public.audit_label(q.actor) AS label,e.trace_id
		FROM public.action_requests q JOIN public.run_events e ON e.action_id=q.id AND e.kind='action.requested' AND e.schema_version=1 WHERE q.project_id=NULLIF($1,'')::uuid AND q.actor=$2 AND q.id=NULLIF($3,'')::uuid
	) INSERT INTO public.iam_events(trace_id,project_id,run_id,action_id,actor_label,
		agent_version,tool_version,model_version,kind,allowed,reason)
	SELECT coalesce(m.trace_id,$4),m.project_id,m.run_id,m.id,m.label,NULLIF($5::bigint,0),NULLIF($6::bigint,0),
		NULLIF($7::bigint,0),$8,$9,$10 FROM (SELECT 1) AS one LEFT JOIN matched m ON true`,
		project,actor,id,trace,versions.Agent,versions.Tool,versions.Model,kind,reason=="ok",reason)
	if e!=nil{return ErrUnavailable};return nil
}
func (s Service) run(ctx context.Context,kind string,assertion Secret,in Input,op operation)(result,error){
	if s.DB==nil{return result{},ErrUnavailable}
	tx,e:=s.DB.BeginTx(ctx,&sql.TxOptions{Isolation:sql.LevelSerializable})
	if e!=nil{return result{},ErrUnavailable};defer tx.Rollback()
	cl,e:=authenticate(ctx,tx,assertion)
	if errors.Is(e,ErrUnavailable){return result{},ErrUnavailable}
	reason:="invalid_identity"
	var out result
	var snap registry.Snapshot
	if e==nil {
		reason="scope_denied"
		if uuid(in.ActionID)&&uuid(in.GrantID) {
			snap,e=s.Catalog.Resolve(ctx,tx,registry.Scope{Tenant:cl.Tenant,Project:cl.Project,Actor:cl.Subject},in.Request)
			if e==nil {
				out,e=op(ctx,tx,cl,snap)
				if errors.Is(e,ErrUnavailable){return result{},ErrUnavailable}
				reason="credential_denied"
				if errors.Is(e,errPolicy){reason="policy_denied"}
				if e==nil{reason="ok";out.snapshot=snap}
			}
		}
	}
	if e:=audit(ctx,tx,kind,reason,cl,in.ActionID,snap.Versions);e!=nil{return result{},e}
	if tx.Commit()!=nil{return result{},ErrUnavailable}
	if reason!="ok"{return result{},ErrDenied}
	return out,nil
}
// Authorize returns a verified identity/registry snapshot, NOT a policy permit
// and never a dispatch instruction. T10 must still enforce policy/approval/quota.
func (s Service) Authorize(ctx context.Context,assertion Secret,in Input)(registry.Snapshot,error){
	r,e:=s.run(ctx,"authorize",assertion,in,func(context.Context,*sql.Tx,Claims,registry.Snapshot)(result,error){return result{},nil})
	return r.snapshot,e
}
var errPolicy=errors.New("policy approval unavailable")
func riskRank(r c.Risk) int {
	switch r{case c.RiskRoutine:return 1;case c.RiskExploratory:return 2;case c.RiskConsequential:return 3;case c.RiskStrategic:return 4}
	return 0
}
type binding struct { version c.Key; digest []byte; until time.Time }
func (s Service) approved(ctx context.Context,tx *sql.Tx,in Input, snap registry.Snapshot)(binding,error){
	active,activeErr:=governance.Active(ctx,tx,snap.Scope.Project,true)
 if activeErr==nil{s.Policy=active.Engine}else if !errors.Is(activeErr,sql.ErrNoRows){return binding{},errPolicy}
 if s.Policy==nil||in.RemainingBusinessCents==nil{return binding{},errPolicy}
	var raw []byte
	var digest string
	var expiry sql.NullTime
	var approved bool
	e:=tx.QueryRowContext(ctx,`SELECT d.payload,encode(p.digest,'hex'),ap.expires_at,
	    (d.verdict='ALLOW' OR (d.verdict='REQUIRE_APPROVAL' AND ap.status='APPROVED'
	      AND ap.expires_at>clock_timestamp()
	      AND ap.binding_hash=sha256(convert_to(jsonb_build_array(q.payload,d.policy_version)::text,'UTF8'))
	      AND EXISTS(SELECT FROM public.run_events ev WHERE ev.action_id=q.id AND ev.kind='approval.resolved'
	          AND ev.schema_version=1 AND ev.status='APPROVED' AND ev.approval_hash=ap.binding_hash
	          AND ev.trace_id=intent.trace_id AND ev.seq>de.seq)))
	FROM public.action_requests q
	JOIN public.action_decisions d ON d.action_id=q.id AND d.project_id=q.project_id AND d.run_id=q.run_id
	JOIN public.policy_versions p ON p.project_id=d.project_id AND p.version=d.policy_version
	JOIN public.run_events intent ON intent.action_id=q.id AND intent.kind='action.requested' AND intent.schema_version=1
	JOIN public.run_events de ON de.action_id=q.id AND de.kind='decision.recorded' AND de.schema_version=1
	LEFT JOIN public.approvals ap ON ap.action_id=q.id
	WHERE q.project_id=$1 AND q.run_id=$2 AND q.id=$3
	AND de.status=d.verdict AND de.policy_version=public.audit_label(d.policy_version)
	AND intent.intent_hash=sha256(convert_to(q.payload::text,'UTF8')) AND intent.intent_hash=de.intent_hash
	AND intent.trace_id=de.trace_id AND intent.seq<de.seq`,snap.Scope.Project,snap.Action.RunID,snap.ActionID).Scan(&raw,&digest,&expiry,&approved)
	if errors.Is(e,sql.ErrNoRows){return binding{},errPolicy};if e!=nil{return binding{},ErrUnavailable}
	stored,e:=c.Decode[c.Decision](raw)
	if e!=nil||!approved||digest!=s.Policy.Digest()||stored.PolicyVersion!=s.Policy.Version(){return binding{},errPolicy}
	decision,e:=Evaluate(s.Policy,snap,in,digest)
	if e!=nil||decision.Verdict==c.VerdictDeny||!reflect.DeepEqual(stored,decision){return binding{},errPolicy}
	d,e:=hex.DecodeString(digest);if e!=nil||len(d)!=32{return binding{},errPolicy}
	until:=snap.GrantExpires
	if expiry.Valid&&expiry.Time.Before(until){until=expiry.Time}
	return binding{stored.PolicyVersion,d,until},nil
}
func newHandle()(Secret,[]byte,error){
	var b [32]byte
	if _,e:=rand.Read(b[:]);e!=nil{return Secret{},nil,ErrUnavailable}
	h:=sha256.Sum256(b[:]);return Secret{base64.RawURLEncoding.EncodeToString(b[:])},h[:],nil
}
func handleDigest(handle Secret)([]byte,error){
	if len(handle.value)!=43{return nil,ErrDenied}
	b,e:=base64.RawURLEncoding.Strict().DecodeString(handle.value)
	if e!=nil||len(b)!=32{return nil,ErrDenied}
	d:=sha256.Sum256(b);return d[:],nil
}
func insertHandle(ctx context.Context,tx *sql.Tx,cl Claims,snap registry.Snapshot,b binding,ttl time.Duration)(Secret,error){
	if ttl<=0||ttl>MaxTTL{return Secret{},ErrDenied}
	var now time.Time
	if tx.QueryRowContext(ctx,"SELECT clock_timestamp()").Scan(&now)!=nil{return Secret{},ErrUnavailable}
	until:=now.Add(ttl)
	for _,t:=range []time.Time{time.Unix(cl.ExpiresAt,0),b.until}{if t.Before(until){until=t}}
	if !until.After(now){return Secret{},ErrDenied}
	handle,d,e:=newHandle();if e!=nil{return Secret{},e}
	var id c.UUID
	e=tx.QueryRowContext(ctx,`INSERT INTO public.iam_credentials(project_id,run_id,action_id,grant_id,actor,key_version,
		assertion_id,digest,policy_version,policy_digest,expires_at)
	VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
	ON CONFLICT(project_id,action_id) WHERE revoked_at IS NULL DO NOTHING RETURNING credential_id`,
		cl.Project,snap.Action.RunID,snap.ActionID,snap.GrantID,cl.Subject,cl.KeyVersion,cl.AssertionID,d,b.version,b.digest,until).Scan(&id)
	if errors.Is(e,sql.ErrNoRows){return Secret{},ErrDenied}
	if e!=nil{return Secret{},ErrUnavailable}
	return handle,nil
}
// Issue returns only a temporary opaque local handle. It is not a provider
// token, and never authorizes a real effect or bypasses T10 approval use.
func (s Service) Issue(ctx context.Context,assertion Secret,in Input,ttl time.Duration)(Secret,error){
	r,e:=s.run(ctx,"issue",assertion,in,func(ctx context.Context,tx *sql.Tx,cl Claims,snap registry.Snapshot)(result,error){
		b,e:=s.approved(ctx,tx,in,snap);if e!=nil{return result{},e}
		h,e:=insertHandle(ctx,tx,cl,snap,b,ttl);return result{secret:h},e
	});return r.secret,e
}
func findHandle(ctx context.Context,tx *sql.Tx,cl Claims,snap registry.Snapshot,b binding,handle Secret)(c.UUID,time.Time,error){
	d,e:=handleDigest(handle);if e!=nil{return "",time.Time{},e}
	var id c.UUID;var until time.Time
	e=tx.QueryRowContext(ctx,`SELECT credential_id,expires_at FROM public.iam_credentials
	WHERE digest=$1 AND project_id=$2 AND run_id=$3 AND action_id=$4 AND grant_id=$5 AND actor=$6
	AND key_version=$7 AND assertion_id=$8 AND policy_version=$9 AND policy_digest=$10
	AND revoked_at IS NULL AND expires_at>clock_timestamp() FOR UPDATE`,
		d,cl.Project,snap.Action.RunID,snap.ActionID,snap.GrantID,cl.Subject,cl.KeyVersion,cl.AssertionID,b.version,b.digest).Scan(&id,&until)
	if errors.Is(e,sql.ErrNoRows){return "",time.Time{},ErrDenied}
	if e!=nil{return "",time.Time{},ErrUnavailable};return id,until,nil
}
// Use rechecks identity, grant, current registry versions, policy and approval.
// T10 must still consume approval and reserve/dispatch atomically. No IO effect.
func (s Service) Use(ctx context.Context,assertion Secret,in Input,handle Secret)(registry.Snapshot,error){
	r,e:=s.run(ctx,"use",assertion,in,func(ctx context.Context,tx *sql.Tx,cl Claims,snap registry.Snapshot)(result,error){
		b,e:=s.approved(ctx,tx,in,snap);if e!=nil{return result{},e}
		_,_,e=findHandle(ctx,tx,cl,snap,b,handle);return result{},e
	});return r.snapshot,e
}
func revokeByID(ctx context.Context,tx *sql.Tx,id c.UUID)error{
	r,e:=tx.ExecContext(ctx,"UPDATE public.iam_credentials SET revoked_at=clock_timestamp() WHERE credential_id=$1 AND revoked_at IS NULL",id)
	if e!=nil{return ErrUnavailable}
	n,e:=r.RowsAffected();if e!=nil||n!=1{return ErrUnavailable};return nil
}
func (s Service) Rotate(ctx context.Context,assertion Secret,in Input,old Secret,ttl time.Duration)(Secret,error){
	r,e:=s.run(ctx,"rotate",assertion,in,func(ctx context.Context,tx *sql.Tx,cl Claims,snap registry.Snapshot)(result,error){
		b,e:=s.approved(ctx,tx,in,snap);if e!=nil{return result{},e}
		id,until,e:=findHandle(ctx,tx,cl,snap,b,old);if e!=nil{return result{},e}
		if ttl<=0||ttl>MaxTTL{return result{},ErrDenied}
		if until.Before(b.until){b.until=until}
		if e=revokeByID(ctx,tx,id);e!=nil{return result{},e}
		h,e:=insertHandle(ctx,tx,cl,snap,b,ttl)
		// A failed insert rolls back the revoke as well.
		if e!=nil{return result{},ErrUnavailable};return result{secret:h},nil
	});return r.secret,e
}
// Revoke is deliberately independent of current business approval: an
// authenticated owner of a credential may invalidate it, never broaden it.
func (s Service) Revoke(ctx context.Context,assertion Secret,in Input,handle Secret)error{
	_,e:=s.run(ctx,"revoke",assertion,in,func(ctx context.Context,tx *sql.Tx,cl Claims,snap registry.Snapshot)(result,error){
		d,e:=handleDigest(handle);if e!=nil{return result{},e}
		var id c.UUID
		e=tx.QueryRowContext(ctx,`SELECT credential_id FROM public.iam_credentials
	WHERE digest=$1 AND project_id=$2 AND run_id=$3 AND action_id=$4 AND grant_id=$5 AND actor=$6 AND revoked_at IS NULL FOR UPDATE`,
			d,cl.Project,snap.Action.RunID,snap.ActionID,snap.GrantID,cl.Subject).Scan(&id)
		if errors.Is(e,sql.ErrNoRows){return result{},ErrDenied};if e!=nil{return result{},ErrUnavailable}
		return result{},revokeByID(ctx,tx,id)
	});return e
}
// RevokeAssertion invalidates the authenticated assertion and all credentials
// tied to it. Trusted operator key retirement uses a higher inactive version.
func (s Service) RevokeAssertion(ctx context.Context,assertion Secret)error{
	if s.DB==nil{return ErrUnavailable}
	tx,e:=s.DB.BeginTx(ctx,&sql.TxOptions{Isolation:sql.LevelSerializable})
	if e!=nil{return ErrUnavailable};defer tx.Rollback()
	cl,e:=authenticate(ctx,tx,assertion)
	if errors.Is(e,ErrUnavailable){return ErrUnavailable}
	reason:="invalid_identity"
	if e==nil{
		_,e=tx.ExecContext(ctx,"INSERT INTO public.iam_revocations(project_id,actor,assertion_id) VALUES($1,$2,$3)",cl.Project,cl.Subject,cl.AssertionID)
		if e!=nil{return ErrUnavailable};reason="ok"
	}
	if e=audit(ctx,tx,"revoke",reason,cl,"",registry.Versions{});e!=nil{return e}
	if tx.Commit()!=nil{return ErrUnavailable}
	if reason!="ok"{return ErrDenied};return nil
}

// Evaluate constructs the policy context exclusively from resolved registry and broker state.
func Evaluate(engine *policy.Engine, snap registry.Snapshot, in Input, digest string)(c.Decision,error){
	// Never lower the operator-approved tool's risk using the case's risk.
	risk:=snap.Risk
	if riskRank(snap.Case.Risk)>riskRank(risk){risk=snap.Case.Risk}
	yes:=true
	return engine.Evaluate(snap.ActionID,snap.Raw,policy.Context{
		ProjectID:snap.Scope.Project,RunID:snap.Action.RunID,TaskID:snap.Action.TaskID,
		Actor:snap.Scope.Actor,Role:snap.Role,Tool:snap.Action.Tool,Resource:snap.Action.Resource,
		RegistryApproved:&yes,TaskReady:&yes,RunStatus:c.RunStatusRunning,PolicyVersion:engine.Version(),
		PolicySHA256:digest,Risk:risk,ScopeResources:snap.Case.Scope.Resources,Currency:"USD",
		QuotedAmountCents:in.QuotedAmountCents,RemainingBusinessCents:in.RemainingBusinessCents})
}
