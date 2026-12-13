// Package quota implements durable call-unit accounting for trusted internal
// services. It does not hold provider credentials, execute models/tools, or
// infer provider-side remaining subscription quota.
package quota

import (
	"context"
	"database/sql"
	"errors"
	"regexp"
	"time"
)

var (
	ErrInvalid = errors.New("invalid quota request")
	ErrScope = errors.New("quota scope not configured or authorized")
	ErrConflict = errors.New("quota idempotency or transition conflict")
	ErrExhausted = errors.New("quota exhausted")
	ErrDeadline = errors.New("quota deadline exceeded")
	ErrState = errors.New("run not accepting dispatch")
	uuid = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	key = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$`)
	requestKey = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`)
	digest = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

type Ledger struct { DB *sql.DB }
type Scope struct {
	ProjectID string `json:"project_id"`
	RunID string `json:"run_id"`
	AgentID string `json:"agent_id"`
}
func (s Scope) validRun() bool { return uuid.MatchString(s.ProjectID) && uuid.MatchString(s.RunID) }
func (s Scope) validAgent() bool { return s.validRun() && key.MatchString(s.AgentID) }
type Limits struct {
	Total int `json:"max_total"`
	Model int `json:"max_model"`
	Tool int `json:"max_tool"`
	Concurrent int `json:"max_concurrent"`
	Deadline time.Time `json:"deadline"`
}
func (l Limits) valid() bool {
	return l.Total>=1 && l.Total<=1000000 && l.Model>=0 && l.Model<=l.Total && l.Tool>=0 && l.Tool<=l.Total &&
		l.Concurrent>=1 && l.Concurrent<=l.Total && !l.Deadline.IsZero() && l.Deadline.Year()>=1 && l.Deadline.Year()<=9999
}
func (l Limits) within(p Limits) bool {
	return l.Total<=p.Total && l.Model<=p.Model && l.Tool<=p.Tool && l.Concurrent<=p.Concurrent && !l.Deadline.After(p.Deadline)
}
func (l Limits) equal(p Limits) bool {
	return l.Total==p.Total && l.Model==p.Model && l.Tool==p.Tool && l.Concurrent==p.Concurrent && l.Deadline.Equal(p.Deadline)
}

type ReserveRequest struct {
	Scope
	RequestID string `json:"request_id"`
	Kind string `json:"kind"`
	Fingerprint string `json:"fingerprint"`
}
type Claim struct {
	Scope
	RequestID string `json:"request_id"`
	LeaseToken string `json:"lease_token"`
}
type Reservation struct {
	ID string `json:"reservation_id"`
	State string `json:"state"`
	LeaseToken string `json:"lease_token,omitempty"`
	LeaseUntil time.Time `json:"lease_until"`
	Deadline time.Time `json:"deadline"`
	Replayed bool `json:"replayed"`
}
type Tokens struct {
	Input *int64 `json:"input_tokens"`
	Output *int64 `json:"output_tokens"`
	CachedInput *int64 `json:"cached_input_tokens"`
}
func (u Tokens) valid() bool {
	for _, n := range []*int64{u.Input,u.Output,u.CachedInput} {
		if n!=nil && *n<0 { return false }
	}
	return true
}
func (u Tokens) empty() bool { return u.Input==nil && u.Output==nil && u.CachedInput==nil }
type Receipt struct {
	Claim
	Outcome string `json:"outcome"`
	Known bool `json:"known"` // true only with trusted evidence of terminal result and cleanup
	EvidenceRef string `json:"evidence_ref"`
	Usage Tokens `json:"usage"`
}
type Counts struct {
	Total int64 `json:"total_calls"`
	Model int64 `json:"model_calls"` // model AND judge
	Tool int64 `json:"tool_calls"`
	Active int64 `json:"active_calls"`
	Held int64 `json:"held_calls"`
	Dispatching int64 `json:"dispatching_calls"`
	Settled int64 `json:"settled_calls"`
	Indeterminate int64 `json:"indeterminate_calls"`
	Released int64 `json:"released_calls"`
}
type Usage struct {
	Scope
	Limits Limits `json:"limits"`
	Counts Counts `json:"counts"`
	Tokens Tokens `json:"tokens"`
	SubscriptionUSDPerCall *float64 `json:"subscription_usd_per_call"`
	CostBasis string `json:"cost_basis"`
}
type row struct {
	Reservation
	Scope
	RequestID, Kind, Fingerprint string
	Active bool
	Outcome, EvidenceRef sql.NullString
	Input, Output, Cached sql.NullInt64
}

func transaction[T any](ctx context.Context,l Ledger,fn func(*sql.Tx)(T,error))(T,error) {
	var zero T
	if l.DB==nil { return zero, ErrScope }
	tx,err:=l.DB.BeginTx(ctx,&sql.TxOptions{Isolation:sql.LevelReadCommitted})
	if err!=nil {return zero,err}
	defer tx.Rollback()
	v,err:=fn(tx)
	if err!=nil {return zero,err}
	if err=tx.Commit();err!=nil{return zero,err}
	return v,nil
}
func noRows(err error) error { if errors.Is(err,sql.ErrNoRows){return ErrScope};return err }

// Use the same project/run row-lock order as the T02 store. Every mutation
// (including recovery and provisioning) serializes on this lock. A separate
// READ COMMITTED aggregate sees all committed reservations after acquiring it.
func lockRun(ctx context.Context,tx *sql.Tx,s Scope)(status string,cap int,err error){
	err=tx.QueryRowContext(ctx,`SELECT r.status,coalesce((c.payload#>>'{limits,max_requests}')::integer,0)
FROM public.runs r JOIN public.cases c ON (r.project_id,r.id)=(c.project_id,c.run_id)
WHERE r.project_id=$1 AND r.id=$2 FOR UPDATE OF r,c`,s.ProjectID,s.RunID).Scan(&status,&cap)
	err=noRows(err)
	return
}
func dbNow(ctx context.Context,tx *sql.Tx)(t time.Time,err error){
	err=tx.QueryRowContext(ctx,"SELECT clock_timestamp()").Scan(&t);return
}
func runLimits(ctx context.Context,tx *sql.Tx,s Scope)(l Limits,err error){
	err=tx.QueryRowContext(ctx,`SELECT max_total,max_model,max_tool,max_concurrent,deadline
FROM gateway_t09.call_quota_runs WHERE project_id=$1 AND run_id=$2`,s.ProjectID,s.RunID).
		Scan(&l.Total,&l.Model,&l.Tool,&l.Concurrent,&l.Deadline)
	return l,noRows(err)
}
func agentLimits(ctx context.Context,tx *sql.Tx,s Scope)(l Limits,active bool,err error){
	err=tx.QueryRowContext(ctx,`SELECT a.max_total,a.max_model,a.max_tool,a.max_concurrent,a.deadline,i.active
FROM gateway_t09.call_quota_agents a JOIN public.identities i ON (a.project_id,a.agent_id)=(i.project_id,i.actor)
WHERE a.project_id=$1 AND a.run_id=$2 AND a.agent_id=$3 FOR SHARE OF i`,s.ProjectID,s.RunID,s.AgentID).
		Scan(&l.Total,&l.Model,&l.Tool,&l.Concurrent,&l.Deadline,&active)
	err=noRows(err)
	return
}

// ConfigureRun and ConfigureAgent are trusted control-plane operations, not
// exposed to workers or model prompts. Identical provisioning is idempotent.
// Policy cannot be changed after initial provisioning in T07.
func (l Ledger) ConfigureRun(ctx context.Context,s Scope,p Limits) error {
	if !s.validRun() || s.AgentID!="" || !p.valid(){return ErrInvalid}
	p.Deadline=p.Deadline.UTC().Truncate(time.Microsecond)
	_,err:=transaction(ctx,l,func(tx *sql.Tx)(bool,error){
		status,cap,err:=lockRun(ctx,tx,s);if err!=nil{return false,err}
		old,err:=runLimits(ctx,tx,s)
		if err==nil {if old.equal(p){return true,nil};return false,ErrConflict}
		if !errors.Is(err,ErrScope){return false,err}
		now,err:=dbNow(ctx,tx);if err!=nil{return false,err}
		if status!="queued" && status!="running" {return false,ErrState}
		if p.Total>cap {return false,ErrInvalid}
		if !p.Deadline.After(now){return false,ErrDeadline}
		_,err=tx.ExecContext(ctx,`INSERT INTO gateway_t09.call_quota_runs
(project_id,run_id,max_total,max_model,max_tool,max_concurrent,deadline) VALUES($1,$2,$3,$4,$5,$6,$7)`,
			s.ProjectID,s.RunID,p.Total,p.Model,p.Tool,p.Concurrent,p.Deadline)
		return err==nil,err
	})
	return err
}
func (l Ledger) ConfigureAgent(ctx context.Context,s Scope,p Limits) error {
	if !s.validAgent() || !p.valid(){return ErrInvalid}
	p.Deadline=p.Deadline.UTC().Truncate(time.Microsecond)
	_,err:=transaction(ctx,l,func(tx *sql.Tx)(bool,error){
		status,_,err:=lockRun(ctx,tx,s);if err!=nil{return false,err}
		r,err:=runLimits(ctx,tx,s);if err!=nil{return false,err}
		old,_,err:=agentLimits(ctx,tx,s)
		if err==nil {if old.equal(p){return true,nil};return false,ErrConflict}
		if !errors.Is(err,ErrScope){return false,err}
		now,err:=dbNow(ctx,tx);if err!=nil{return false,err}
		if status!="queued" && status!="running" {return false,ErrState}
		if !p.within(r){return false,ErrInvalid}
		if !p.Deadline.After(now){return false,ErrDeadline}
		var active bool
		err=tx.QueryRowContext(ctx,`SELECT active FROM public.identities WHERE project_id=$1 AND actor=$2 FOR SHARE`,s.ProjectID,s.AgentID).Scan(&active)
		if err!=nil{return false,noRows(err)};if !active{return false,ErrScope}
		_,err=tx.ExecContext(ctx,`INSERT INTO gateway_t09.call_quota_agents
(project_id,run_id,agent_id,max_total,max_model,max_tool,max_concurrent,deadline) VALUES($1,$2,$3,$4,$5,$6,$7,$8)`,
			s.ProjectID,s.RunID,s.AgentID,p.Total,p.Model,p.Tool,p.Concurrent,p.Deadline)
		return err==nil,err
	})
	return err
}

const rowFields = `reservation_id::text, state, lease_token::text, lease_until, deadline,
 project_id::text,run_id::text,agent_id,request_id,kind,encode(fingerprint,'hex'),active,
 outcome,evidence_ref,input_tokens,output_tokens,cached_input_tokens`
func scanRow(q *sql.Row)(v row,err error){
	err=q.Scan(&v.ID,&v.State,&v.LeaseToken,&v.LeaseUntil,&v.Deadline,
		&v.ProjectID,&v.RunID,&v.AgentID,&v.RequestID,&v.Kind,&v.Fingerprint,&v.Active,
		&v.Outcome,&v.EvidenceRef,&v.Input,&v.Output,&v.Cached)
	return
}
func lookup(ctx context.Context,tx *sql.Tx,id string)(row,error){
	return scanRow(tx.QueryRowContext(ctx,"SELECT "+rowFields+" FROM gateway_t09.call_quota_reservations WHERE request_id=$1",id))
}
func (v row) matches(r ReserveRequest)bool{
	return v.Scope==r.Scope && v.RequestID==r.RequestID && v.Kind==r.Kind && v.Fingerprint==r.Fingerprint
}
func (v row) replay(r ReserveRequest)(Reservation,error){
	if !v.matches(r){return Reservation{},ErrConflict}
	out:=v.Reservation;out.LeaseToken="";out.Replayed=true;return out,nil
}
func (v row) owns(c Claim)bool{
	return v.Scope==c.Scope && v.RequestID==c.RequestID && v.LeaseToken==c.LeaseToken
}
func validClaim(c Claim)bool{
	return c.validAgent() && requestKey.MatchString(c.RequestID) && uuid.MatchString(c.LeaseToken)
}

// Held expiry is proof of non-dispatch because Dispatch atomically checks
// the same row and deadline. A dispatching expiry is NOT proof of cleanup:
// retain its count AND concurrency slot until trusted cleanup/reconciliation.
func recoverLocked(ctx context.Context,tx *sql.Tx,s Scope) error {
	_,err:=tx.ExecContext(ctx,`UPDATE gateway_t09.call_quota_reservations
SET state='released',active=false,updated_at=clock_timestamp()
WHERE project_id=$1 AND run_id=$2 AND state='held' AND lease_until<=clock_timestamp()`,s.ProjectID,s.RunID)
	if err!=nil{return err}
	_,err=tx.ExecContext(ctx,`UPDATE gateway_t09.call_quota_reservations
SET state='indeterminate',outcome='unknown',updated_at=clock_timestamp()
WHERE project_id=$1 AND run_id=$2 AND state='dispatching' AND lease_until<=clock_timestamp()`,s.ProjectID,s.RunID)
	return err
}
func (l Ledger) Recover(ctx context.Context,s Scope) error {
	if !s.validRun() || s.AgentID!=""{return ErrInvalid}
	_,err:=transaction(ctx,l,func(tx *sql.Tx)(bool,error){
		if _,_,err:=lockRun(ctx,tx,s);err!=nil{return false,err}
		if _,err:=runLimits(ctx,tx,s);err!=nil{return false,err}
		err:=recoverLocked(ctx,tx,s);return err==nil,err
	})
	return err
}
func count(ctx context.Context,tx *sql.Tx,s Scope)(c Counts,err error){
	err=tx.QueryRowContext(ctx,`SELECT
count(*) FILTER (WHERE state<>'released'),
count(*) FILTER (WHERE state<>'released' AND kind IN ('model','judge')),
count(*) FILTER (WHERE state<>'released' AND kind='tool'),
count(*) FILTER (WHERE active),
count(*) FILTER (WHERE state='held'),count(*) FILTER (WHERE state='dispatching'),
count(*) FILTER (WHERE state='settled'),count(*) FILTER (WHERE state='indeterminate'),
count(*) FILTER (WHERE state='released')
FROM gateway_t09.call_quota_reservations WHERE project_id=$1 AND run_id=$2 AND ($3::text='' OR agent_id=$3)`,
		s.ProjectID,s.RunID,s.AgentID).Scan(&c.Total,&c.Model,&c.Tool,&c.Active,&c.Held,&c.Dispatching,&c.Settled,&c.Indeterminate,&c.Released)
	return
}
func available(c Counts,p Limits,kind string)bool{
	if c.Total>=int64(p.Total)||c.Active>=int64(p.Concurrent){return false}
	if kind=="tool"{return c.Tool<int64(p.Tool)}
	return c.Model<int64(p.Model)
}
func minTime(a,b time.Time)time.Time{if a.Before(b){return a};return b}

// Reserve grants a one-time held slot; replay never hands out a second
// dispatch capability. Unique request_id also resolves cross-run races.
func (l Ledger) Reserve(ctx context.Context,r ReserveRequest)(Reservation,error){
	if !r.validAgent() || !requestKey.MatchString(r.RequestID) || !digest.MatchString(r.Fingerprint) ||
		(r.Kind!="model" && r.Kind!="judge" && r.Kind!="tool"){return Reservation{},ErrInvalid}
	return transaction(ctx,l,func(tx *sql.Tx)(Reservation,error){
		var zero Reservation
		status,cap,err:=lockRun(ctx,tx,r.Scope);if err!=nil{return zero,err}
		run,err:=runLimits(ctx,tx,r.Scope);if err!=nil{return zero,err}
		agent,active,err:=agentLimits(ctx,tx,r.Scope);if err!=nil{return zero,err}
		if !active{return zero,ErrScope}
		if err=recoverLocked(ctx,tx,r.Scope);err!=nil{return zero,err}
		existing,err:=lookup(ctx,tx,r.RequestID)
		if err==nil{return existing.replay(r)}
		if !errors.Is(err,sql.ErrNoRows){return zero,err}
		if status!="running"{return zero,ErrState}
		if !run.valid()||!agent.valid()||run.Total>cap||!agent.within(run){return zero,ErrScope}
		now,err:=dbNow(ctx,tx);if err!=nil{return zero,err}
		deadline:=minTime(run.Deadline,agent.Deadline)
		if !deadline.After(now){return zero,ErrDeadline}
		all:=r.Scope;all.AgentID=""
		rc,err:=count(ctx,tx,all);if err!=nil{return zero,err}
		ac,err:=count(ctx,tx,r.Scope);if err!=nil{return zero,err}
		if !available(rc,run,r.Kind)||!available(ac,agent,r.Kind){return zero,ErrExhausted}
		v,err:=scanRow(tx.QueryRowContext(ctx,`INSERT INTO gateway_t09.call_quota_reservations
(request_id,project_id,run_id,agent_id,kind,fingerprint,state,active,lease_until,deadline)
VALUES($1,$2,$3,$4,$5,decode($6,'hex'),'held',true,$7,$8)
ON CONFLICT(request_id) DO NOTHING RETURNING `+rowFields,
			r.RequestID,r.ProjectID,r.RunID,r.AgentID,r.Kind,r.Fingerprint,minTime(now.Add(15*time.Second),deadline),deadline))
		if errors.Is(err,sql.ErrNoRows){
			existing,err=lookup(ctx,tx,r.RequestID);if err!=nil{return zero,err};return existing.replay(r)
		}
		return v.Reservation,err
	})
}

// Dispatch is the sole transition granting permission to execute once. Even
// the same lease token cannot successfully claim twice; a lost response is
// intentionally indeterminate rather than a new execution.
func (l Ledger) Dispatch(ctx context.Context,c Claim,leaseSeconds int)(Reservation,error){
	return transaction(ctx,l,func(tx *sql.Tx)(Reservation,error){return DispatchTx(ctx,tx,c,leaseSeconds)})
}

// DispatchTx lets the Broker consume the same call lease in the authorization transaction.
func DispatchTx(ctx context.Context, tx *sql.Tx, c Claim, leaseSeconds int)(Reservation,error){
	if tx==nil || !validClaim(c)||leaseSeconds<1||leaseSeconds>930{return Reservation{},ErrInvalid}
		var zero Reservation
		status,_,err:=lockRun(ctx,tx,c.Scope);if err!=nil{return zero,err}
		_,active,err:=agentLimits(ctx,tx,c.Scope);if err!=nil{return zero,err}
		if !active{return zero,ErrScope};if status!="running"{return zero,ErrState}
		v,err:=lookup(ctx,tx,c.RequestID);if err!=nil{return zero,noRows(err)}
		if !v.owns(c)||v.State!="held"{return zero,ErrConflict}
		now,err:=dbNow(ctx,tx);if err!=nil{return zero,err}
		if !v.LeaseUntil.After(now)||!v.Deadline.After(now){return zero,ErrDeadline}
		// Bound the lease by the policy deadline. Expired dispatch remains active.
		v,err=scanRow(tx.QueryRowContext(ctx,`UPDATE gateway_t09.call_quota_reservations
SET state='dispatching',dispatched_at=clock_timestamp(),updated_at=clock_timestamp(),lease_until=$2
WHERE request_id=$1 AND state='held' AND lease_until>clock_timestamp() AND deadline>clock_timestamp()
RETURNING `+rowFields,c.RequestID,minTime(now.Add(time.Duration(leaseSeconds)*time.Second),v.Deadline)))
		if errors.Is(err,sql.ErrNoRows){return zero,ErrDeadline}
		out:=v.Reservation;out.LeaseToken="";return out,err
}

func (l Ledger) Release(ctx context.Context,c Claim)error{
	if !validClaim(c){return ErrInvalid}
	_,err:=transaction(ctx,l,func(tx *sql.Tx)(bool,error){
		if _,_,err:=lockRun(ctx,tx,c.Scope);err!=nil{return false,err}
		v,err:=lookup(ctx,tx,c.RequestID);if err!=nil{return false,noRows(err)}
		if !v.owns(c){return false,ErrConflict}
		if v.State=="released"{return true,nil}
		if v.State!="held"{return false,ErrConflict}
		_,err=tx.ExecContext(ctx,`UPDATE gateway_t09.call_quota_reservations SET state='released',active=false,
updated_at=clock_timestamp() WHERE request_id=$1`,c.RequestID)
		return err==nil,err
	})
	return err
}
func equalToken(a sql.NullInt64,b *int64)bool{
	return (!a.Valid && b==nil)||(a.Valid && b!=nil && a.Int64==*b)
}
func validReceipt(r Receipt)bool{
	return validClaim(r.Claim)&&key.MatchString(r.EvidenceRef)&&r.Usage.valid()&&
		(r.Outcome=="completed"||r.Outcome=="failed"||r.Outcome=="cancelled"||r.Outcome=="timed_out"||r.Outcome=="unknown")&&
		(!r.Known||r.Outcome!="unknown")
}

// Finish is invoked only AFTER the trusted adapter has completed child cleanup.
// Even an unknown outcome consumes the dispatched call; no release/refund is
// available after dispatch. Reconciliation can settle an indeterminate row
// with a new trusted receipt, but never refunds it.
func (l Ledger) Finish(ctx context.Context,r Receipt)error{
	if !validReceipt(r){return ErrInvalid}
	_,err:=transaction(ctx,l,func(tx *sql.Tx)(bool,error){
		if _,_,err:=lockRun(ctx,tx,r.Scope);err!=nil{return false,err}
		v,err:=lookup(ctx,tx,r.RequestID);if err!=nil{return false,noRows(err)}
		if !v.owns(r.Claim)||(v.Kind=="tool"&&!r.Usage.empty()){return false,ErrConflict}
		state:="indeterminate";if r.Known{state="settled"}
		if !v.Active && v.State==state && v.Outcome.Valid && v.Outcome.String==r.Outcome &&
			v.EvidenceRef.Valid && v.EvidenceRef.String==r.EvidenceRef &&
			equalToken(v.Input,r.Usage.Input)&&equalToken(v.Output,r.Usage.Output)&&equalToken(v.Cached,r.Usage.CachedInput){return true,nil}
		if v.State!="dispatching" && v.State!="indeterminate"{return false,ErrConflict}
		// Unknown cleanup receipt cannot overwrite an already recorded receipt.
		if v.State=="indeterminate" && !v.Active && !r.Known{return false,ErrConflict}
		_,err=tx.ExecContext(ctx,`UPDATE gateway_t09.call_quota_reservations
SET state=$2,active=false,outcome=$3,evidence_ref=$4,input_tokens=$5,output_tokens=$6,
cached_input_tokens=$7,updated_at=clock_timestamp() WHERE request_id=$1`,
			r.RequestID,state,r.Outcome,r.EvidenceRef,r.Usage.Input,r.Usage.Output,r.Usage.CachedInput)
		return err==nil,err
	})
	return err
}
func ptr(v sql.NullInt64)*int64{if !v.Valid{return nil};x:=v.Int64;return &x}
func (l Ledger) ReadUsage(ctx context.Context,s Scope)(Usage,error){
	if !s.validRun()||(s.AgentID!=""&&!s.validAgent()){return Usage{},ErrInvalid}
	return transaction(ctx,l,func(tx *sql.Tx)(Usage,error){
		out:=Usage{Scope:s,CostBasis:"N/A"}
		if _,_,err:=lockRun(ctx,tx,s);err!=nil{return out,err}
		var err error
		out.Limits,err=runLimits(ctx,tx,s);if err!=nil{return out,err}
		if s.AgentID!=""{out.Limits,_,err=agentLimits(ctx,tx,s);if err!=nil{return out,err}}
		if err=recoverLocked(ctx,tx,s);err!=nil{return out,err}
		out.Counts,err=count(ctx,tx,s);if err!=nil{return out,err}
		var in,output,cached sql.NullInt64
		// No reported tokens (or any unknown component) is null, not zero.
		err=tx.QueryRowContext(ctx,`SELECT
CASE WHEN count(*)>0 AND count(input_tokens)=count(*) THEN sum(input_tokens)::bigint END,
CASE WHEN count(*)>0 AND count(output_tokens)=count(*) THEN sum(output_tokens)::bigint END,
CASE WHEN count(*)>0 AND count(cached_input_tokens)=count(*) THEN sum(cached_input_tokens)::bigint END
FROM gateway_t09.call_quota_reservations WHERE project_id=$1 AND run_id=$2
AND ($3::text='' OR agent_id=$3) AND kind IN ('model','judge') AND dispatched_at IS NOT NULL`,
			s.ProjectID,s.RunID,s.AgentID).Scan(&in,&output,&cached)
		out.Tokens=Tokens{Input:ptr(in),Output:ptr(output),CachedInput:ptr(cached)}
		return out,err
	})
}
