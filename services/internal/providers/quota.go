package providers

import (
	"context"
	"encoding/hex"
	"errors"
	"net/http"
	"net/url"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

// NewQuotaServer is the enabled service constructor. Legacy constructors
// remain only for isolated T06 fixtures and the disabled probe.
func NewQuotaServer(token string, models map[string]string, adapter Adapter, dir string, gate quota.Gate)(*Server,error) {
	if gate == nil { return nil,errors.New("quota gate required") }
	s,err := NewPersistentServer(token,models,adapter,dir)
	if err != nil { return nil,err }
	for _, en := range s.jobs {
		if en.recoveredReceipt == nil { continue }
		ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
		err := gate.Finish(ctx, *en.recoveredReceipt)
		cancel()
		if err == nil { err = s.journal.saveReceipt(en, nil) }
		if err != nil {
			s.Close()
			_ = s.Release()
			return nil, errors.New("quota receipt reconciliation failed")
		}
	}
	s.quota = gate
	return s,nil
}
func (r Request) quotaScope() quota.Scope {
	return quota.Scope{ProjectID:r.ProjectID,RunID:r.RunID,AgentID:r.AgentID}
}
func quotaProblem(err error)*Problem {
	n,code := quota.Status(err)
	return &Problem{n,code}
}
func (s *Server) usage(w http.ResponseWriter,r *http.Request) {
	if s.quota == nil { fail(w,503,"quota_unavailable");return }
	q,err := url.ParseQuery(r.URL.RawQuery)
	if err != nil || len(q["project_id"]) != 1 || len(q["run_id"]) != 1 || len(q["agent_id"]) > 1 {
		fail(w,400,"quota_invalid");return
	}
	for k := range q { if k != "project_id" && k != "run_id" && k != "agent_id" { fail(w,400,"quota_invalid");return } }
	u,err := s.quota.ReadUsage(r.Context(),quota.Scope{ProjectID:q.Get("project_id"),RunID:q.Get("run_id"),AgentID:q.Get("agent_id")})
	if err != nil { p:=quotaProblem(err);fail(w,p.HTTP,p.Code);return }
	reply(w,200,u)
}
func (s *Server) reserveQuota(ctx context.Context,req Request,digest [32]byte)(*quota.Claim,time.Time,*Problem) {
	if s.quota == nil { return nil,time.Time{},nil } // isolated fixture constructor only
	kind := req.Purpose
	if kind == "" { kind = "model" }
	v,err := s.quota.Reserve(ctx,quota.ReserveRequest{Scope:req.quotaScope(),RequestID:req.RequestID,Kind:kind,Fingerprint:hex.EncodeToString(digest[:])})
	if err != nil { return nil,time.Time{},quotaProblem(err) }
	// A ledger replay without a matching journal is never new dispatch permission.
	if v.Replayed || v.State != "held" || v.LeaseToken == "" { return nil,time.Time{},&Problem{409,"quota_replay"} }
	return &quota.Claim{Scope:req.quotaScope(),RequestID:req.RequestID,LeaseToken:v.LeaseToken},v.Deadline,nil
}
func (s *Server) releaseQuota(c *quota.Claim) {
	if c == nil { return }
	ctx,cancel := context.WithTimeout(context.Background(),4*time.Second)
	defer cancel()
	// SQL rejects release after dispatch; the ledger recovers unclaimed holds.
	_ = s.quota.Release(ctx,*c)
}
func (s *Server) dispatchQuota(ctx context.Context,c *quota.Claim,seconds int)*Problem {
	if c == nil { return nil }
	if err := ctx.Err(); err != nil { s.releaseQuota(c);return &Problem{409,"cancelled_before_dispatch"} }
	_,err := s.quota.Dispatch(ctx,*c,seconds+15)
	if err != nil {
		s.releaseQuota(c)
		return quotaProblem(err)
	}
	return nil
}
func (s *Server) finishQuota(c *quota.Claim,j Job,result Result)*Problem {
	if c == nil { return nil }
	var usage quota.Tokens
	if result.Usage != nil { usage = quota.Tokens{Input:result.Usage.InputTokens,Output:result.Usage.OutputTokens,CachedInput:result.Usage.CachedInputTokens} }
	ctx,cancel := context.WithTimeout(context.Background(),4*time.Second)
	defer cancel()
	receipt := quota.Receipt{Claim:*c,Outcome:j.Status,Known:j.Status=="completed",EvidenceRef:j.ID,Usage:usage}
	if s.journal != nil {
		if err := s.journal.saveReceipt(s.jobs[j.ID], &receipt); err != nil { return &Problem{503,"quota_reconciliation_required"} }
	}
	err := s.quota.Finish(ctx,receipt)
	if err == nil && s.journal != nil { err = s.journal.saveReceipt(s.jobs[j.ID], nil) }
	if err != nil { return &Problem{503,"quota_reconciliation_required"} }
	return nil
}
