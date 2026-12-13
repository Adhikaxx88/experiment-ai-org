//go:build linux

package providers

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
)

func TestPersistentReplayAndLock(t *testing.T) {
	dir:=t.TempDir()
	if err:=os.Chmod(dir,0700);err!=nil{t.Fatal(err)}
	var calls atomic.Int32
	a:=adapterFunc(func(context.Context,string,Request)(Result,*Problem){
		calls.Add(1)
		return Result{OutputText:"ok"},nil
	})
	models:=map[string]string{"test":"test-model"}
	open:=func()*Server{
		s,e:=NewPersistentServer(token,models,a,dir)
		if e!=nil{t.Fatal(e)}
		return s
	}
	first:=open()
	if other,e:=NewPersistentServer(token,models,a,dir);e==nil{
		other.Close();_ = other.Release();t.Fatal("second owner acquired journal")
	}
	id:=jobID(t,check(t,first,"POST","/v1/jobs",input,token,202,"running"))
	waitJob(t,first,id,"completed")
	first.Close()
	if e:=first.Release();e!=nil{t.Fatal(e)}
	b,e:=os.ReadFile(filepath.Join(dir,id+".json"))
	if e!=nil || strings.Contains(string(b),"hello") || strings.Contains(string(b),token) {t.Fatal("reservation contains private payload or is unreadable")}
	second:=open()
	defer func(){second.Close();_ = second.Release()}()
	got:=jobID(t,check(t,second,"POST","/v1/jobs",input,token,200,"job_result_unavailable_after_restart"))
	if got!=id || calls.Load()!=1{t.Fatal("restart dispatched replay")}
	check(t,second,"POST","/v1/jobs",strings.Replace(input,"hello","other",1),token,409,"idempotency_conflict")
	next:=strings.Replace(input,"r1","r2",1)
	id2:=jobID(t,check(t,second,"POST","/v1/jobs",next,token,202,"running"))
	waitJob(t,second,id2,"completed")
	if calls.Load()!=2{t.Fatal("new request not dispatched exactly once")}
}

func TestCorruptJournalFailsClosed(t *testing.T){
	dir:=t.TempDir()
	if e:=os.Chmod(dir,0700);e!=nil{t.Fatal(e)}
	if e:=os.WriteFile(filepath.Join(dir,"job_"+strings.Repeat("a",32)+".json"),[]byte("{broken"),0600);e!=nil{t.Fatal(e)}
	s,e:=NewPersistentServer(token,map[string]string{"test":"test-model"},adapterFunc(func(context.Context,string,Request)(Result,*Problem){panic("must not execute")}),dir)
	if e==nil{s.Close();_ = s.Release();t.Fatal("corrupt journal accepted")}
}

func TestRegistryValidation(t *testing.T){
	for _,raw:=range []string{"","{}","null",`{"test":"a","test":"b"}`,`{"test":"--help"}`,`{"test":null}`,`{"test":"abc def"}`,`{"bad key":"abc"}`}{
		if _,err:=ParseRegistry(raw);err==nil{t.Fatalf("invalid catalog accepted: %s",raw)}
	}
	if models,err:=ParseRegistry(`{"test":"test-model"}`);err!=nil || models["test"]!="test-model"{t.Fatal("valid catalog rejected")}
}

func TestTrustedClientAndEvaluatorGate(t *testing.T){
	s:=setup(t,adapterFunc(func(context.Context,string,Request)(Result,*Problem){return Result{OutputText:`{"score":1}`},nil}))
	h:=httptest.NewServer(s);defer h.Close()
	c,e:=NewClient(h.URL,token);if e!=nil{t.Fatal(e)}
	req:=Request{RequestID:"judge-1",RunID:"run1",Provider:"codex",Model:"test",Prompt:"hello",Schema:json.RawMessage(validSchema)}
	j,e:=c.Submit(context.Background(),req)
	if e!=nil{t.Fatal(e)}
	waitJob(t,s,j.ID,"completed")
	j,e=c.Get(context.Background(),j.ID)
	if e!=nil{t.Fatal(e)}
	data,e:=EvaluatorJSON(j,[]byte(validSchema))
	if e!=nil || string(data)!=`{"score":1}`{t.Fatal("valid judge result rejected")}
	j.Output.OutputJSON=json.RawMessage(`{"score":0}`)
	if _,e=EvaluatorJSON(j,[]byte(validSchema));e==nil{t.Fatal("inconsistent judge output accepted")}
	j.Status="failed"
	if _,e=EvaluatorJSON(j,[]byte(validSchema));e==nil{t.Fatal("failed result accepted")}
	// Redirects must not forward the private service token.
	var redirected atomic.Bool
	target:=httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter,*http.Request){redirected.Store(true)}));defer target.Close()
	redir:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){http.Redirect(w,r,target.URL,307)}));defer redir.Close()
	c,e=NewClient(redir.URL,token);if e!=nil{t.Fatal(e)}
	if _,e=c.Submit(context.Background(),req);e==nil || redirected.Load(){t.Fatal("followed gateway redirect")}
}
