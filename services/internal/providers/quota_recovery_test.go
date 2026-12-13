//go:build linux

package providers

import (
	"context"
	"errors"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

type interruptedSettlement struct {
	quota.Gate
	retry bool
	receipts []quota.Receipt
}

func (g *interruptedSettlement) Reserve(context.Context, quota.ReserveRequest) (quota.Reservation,error) {
	return quota.Reservation{State:"held",LeaseToken:"581b1cc8-80ae-46a1-9a97-7757d6ebe262",Deadline:time.Now().Add(time.Minute)},nil
}

func (g *interruptedSettlement) Dispatch(context.Context, quota.Claim, int) (quota.Reservation,error) {
	return quota.Reservation{State:"dispatching"},nil
}

func (g *interruptedSettlement) Finish(_ context.Context,r quota.Receipt) error {
	g.receipts = append(g.receipts,r)
	if !g.retry {return errors.New("simulated lost ledger acknowledgement")}
	return nil
}

func TestInterruptedSettlementRestartsWithoutDispatch(t *testing.T) {
	dir:=t.TempDir()
	if err:=os.Chmod(dir,0700);err!=nil{t.Fatal(err)}
	gate:=new(interruptedSettlement)
	calls:=0
	adapter:=adapterFunc(func(context.Context,string,Request)(Result,*Problem){calls++;return Result{OutputText:"ok"},nil})
	open:=func()(*Server,error){return NewQuotaServer(token,map[string]string{"test":"test-model"},adapter,dir,gate)}
	s,err:=open();if err!=nil{t.Fatal(err)}
	req:=strings.Replace(input,`"run_id":"run1"`,`"run_id":"26071ee2-2ea7-4b5b-b4c5-2843e3f24c40","project_id":"5f47382d-5572-4817-ba7d-c32d1491b19e","agent_id":"worker1"`,1)
	id:=jobID(t,check(t,s,"POST","/v1/jobs",req,token,202,"running"))
	waitJob(t,s,id,"failed")
	s.Close();if err:=s.Release();err!=nil{t.Fatal(err)}
	if _,err:=open();err==nil{t.Fatal("admitted jobs with unresolved settlement")}
	gate.retry=true
	s,err=open();if err!=nil{t.Fatal(err)}
	defer func(){s.Close();_ = s.Release()}()
	check(t,s,"POST","/v1/jobs",req,token,200,"job_result_unavailable_after_restart")
	if calls!=1 || len(gate.receipts)!=3 || gate.receipts[0]!=gate.receipts[2] || !gate.receipts[2].Known || gate.receipts[2].EvidenceRef!=id {
		t.Fatal("reconciliation changed receipt or dispatched again")
	}
}
