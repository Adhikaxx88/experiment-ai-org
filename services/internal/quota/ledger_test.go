package quota

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync"
	"testing"
	"time"

	_ "github.com/lib/pq"
)

const (
	fixtureProject = "10000000-0000-4000-a000-000000000001"
	fixtureRun = "20000000-0000-4000-a000-000000000002"
	restartProject = "10000000-0000-4000-a000-000000000003"
	restartRun = "20000000-0000-4000-a000-000000000004"
	testToken = "synthetic-quota-test-token-0123456789"
)
var testContext = context.Background()

func testDB(t *testing.T,mode string)*sql.DB {
	t.Helper()
	if os.Getenv("NUSA_T07_TEST")!=mode {t.Skip("run python scripts/check_t07.py in a disposable database")}
	nonce:=os.Getenv("NUSA_T07_TEST_NONCE")
	if len(nonce)<24 {t.Fatal("missing synthetic database marker")}
	db,e:=sql.Open("postgres","sslmode=disable connect_timeout=2")
	if e!=nil {t.Fatal(e)}
	t.Cleanup(func(){db.Close()})
	var found string
	if e=db.QueryRow(`SELECT nonce FROM public.t07_test_cluster`).Scan(&found);e!=nil||found!=nonce {
		t.Fatal("refusing a non-fixture database")
	}
	db.SetMaxOpenConns(12)
	return db
}
func must(t *testing.T,e error){t.Helper();if e!=nil{t.Fatal(e)}}
func wantErr(t *testing.T,e,want error){
	t.Helper()
	if !errors.Is(e,want){t.Fatalf("got %v; want %v",e,want)}
}
func createScope(t *testing.T,db *sql.DB,project,run string,total int)Scope{
	t.Helper()
	if project==""{must(t,db.QueryRow("SELECT gen_random_uuid()::text,gen_random_uuid()::text").Scan(&project,&run))}
	tx,e:=db.Begin();must(t,e);defer tx.Rollback()
	_,e=tx.Exec("INSERT INTO public.projects(id,name) VALUES($1::uuid,'quota-test-'||$1::uuid::text)",project);must(t,e)
	_,e=tx.Exec("INSERT INTO public.runs(id,project_id,goal,status) VALUES($1,$2,'synthetic quota','running')",run,project);must(t,e)
	_,e=tx.Exec(`INSERT INTO public.cases(project_id,case_id,run_id,owner_id,request_key,config_version,payload)
VALUES($1::uuid,'case-'||$2::uuid::text,$2::uuid,'owner','create-'||$2::uuid::text,'v1',
jsonb_build_object('schema_version','1.0','case_id','case-'||$2::uuid::text,'goal','synthetic quota',
'domain','test','owner','owner','scope',jsonb_build_object('project',$1::uuid::text,'resources',jsonb_build_array('fixture')),
'risk','consequential','input_refs',jsonb_build_array(),'limits',jsonb_build_object('max_requests',$3::int,'business_cents',0),
'success_criteria',jsonb_build_array('quota verified'),'evidence',jsonb_build_array('receipt')))`,project,run,total);must(t,e)
	_,e=tx.Exec("INSERT INTO public.identities(project_id,actor,human_owner,active) VALUES($1,'judge','owner',true),($1,'agent-b','owner',true)",project);must(t,e)
	must(t,tx.Commit())
	return Scope{ProjectID:project,RunID:run,AgentID:"judge"}
}
func runScope(s Scope)Scope{s.AgentID="";return s}
func policy(total,model,tool,concurrent int,d time.Duration)Limits{
	return Limits{Total:total,Model:model,Tool:tool,Concurrent:concurrent,Deadline:time.Now().Add(d).UTC().Truncate(time.Microsecond)}
}
func provision(t *testing.T,l Ledger,s Scope,p Limits){
	t.Helper()
	must(t,l.ConfigureRun(testContext,runScope(s),p))
	must(t,l.ConfigureAgent(testContext,s,p))
}
func req(s Scope,id,kind string)ReserveRequest{
	return ReserveRequest{Scope:s,RequestID:s.RunID+"-"+id,Kind:kind,Fingerprint:strings.Repeat("a",64)}
}
func hold(t *testing.T,g Gate,r ReserveRequest)(Reservation,Claim){
	t.Helper()
	v,e:=g.Reserve(testContext,r);must(t,e)
	if v.Replayed||v.State!="held"||!uuid.MatchString(v.LeaseToken){t.Fatalf("invalid new hold: %s",v.State)}
	return v,Claim{Scope:r.Scope,RequestID:r.RequestID,LeaseToken:v.LeaseToken}
}
func dispatch(t *testing.T,g Gate,c Claim,seconds int){
	t.Helper()
	v,e:=g.Dispatch(testContext,c,seconds);must(t,e)
	if v.State!="dispatching"||v.LeaseToken!=""{t.Fatal("dispatch result invalid")}
}
func receipt(c Claim,outcome string,known bool)Receipt{
	return Receipt{Claim:c,Outcome:outcome,Known:known,EvidenceRef:"synthetic-receipt"}
}
func usage(t *testing.T,g Gate,s Scope)Usage{
	t.Helper()
	u,e:=g.ReadUsage(testContext,s);must(t,e)
	if u.CostBasis!="N/A"||u.SubscriptionUSDPerCall!=nil{t.Fatal("invented subscription cost")}
	return u
}

func TestQuotaLedger(t *testing.T){
	db:=testDB(t,"ledger")
	l:=Ledger{DB:db}
	t.Run("atomic last slot, replay and judge",func(t *testing.T){
		s:=createScope(t,db,"","",10)
		provision(t,l,s,policy(10,10,0,10,time.Hour))
		for i:=0;i<8;i++{
			_,c:=hold(t,l,req(s,fmt.Sprint(i),"model"));dispatch(t,l,c,30)
			must(t,l.Finish(testContext,receipt(c,"completed",true)))
		}
		_,ninth:=hold(t,l,req(s,"ninth","model"))
		type answer struct{r ReserveRequest;v Reservation;err error}
		ch:=make(chan answer,2);var wg sync.WaitGroup
		for _,id:=range []string{"left","right"}{
			wg.Add(1)
			go func(id string){defer wg.Done();r:=req(s,id,"judge");v,e:=l.Reserve(testContext,r);ch<-answer{r,v,e}}(id)
		}
		wg.Wait();close(ch)
		var winner answer;wins,denied:=0,0
		for a:=range ch{
			if a.err==nil{wins++;winner=a}else if errors.Is(a.err,ErrExhausted){denied++}else{t.Fatal(a.err)}
		}
		if wins!=1||denied!=1{t.Fatalf("winners=%d denied=%d",wins,denied)}
		u:=usage(t,l,runScope(s))
		if u.Counts.Total!=10||u.Counts.Model!=10||u.Counts.Held!=2||u.Counts.Settled!=8{t.Fatalf("bad counts %+v",u.Counts)}
		v,e:=l.Reserve(testContext,winner.r);must(t,e)
		if !v.Replayed||v.ID!=winner.v.ID||v.LeaseToken!=""{t.Fatal("replay issued a capability")}
		changed:=winner.r;changed.Fingerprint=strings.Repeat("b",64)
		_,e=l.Reserve(testContext,changed);wantErr(t,e,ErrConflict)
		must(t,l.Release(testContext,ninth));must(t,l.Release(testContext,ninth))
		if u=usage(t,l,runScope(s));u.Counts.Total!=9||u.Counts.Released!=1{t.Fatal("release did not restore only the held slot")}
		_,next:=hold(t,l,req(s,"next","model"));dispatch(t,l,next,30)
		_,e=l.Dispatch(testContext,next,30);wantErr(t,e,ErrConflict)
		wantErr(t,l.Release(testContext,next),ErrConflict)
	})
	t.Run("scope, immutable policies, model tool agent and concurrency",func(t *testing.T){
		s:=createScope(t,db,"","",5)
		p:=policy(5,2,3,1,time.Hour)
		must(t,l.ConfigureRun(testContext,runScope(s),p))
		_,e:=l.Reserve(testContext,req(s,"no-agent","model"));wantErr(t,e,ErrScope)
		a:=p;a.Model=1;a.Tool=1;a.Total=2
		must(t,l.ConfigureAgent(testContext,s,a));must(t,l.ConfigureAgent(testContext,s,a))
		changed:=a;changed.Model=2
		wantErr(t,l.ConfigureAgent(testContext,s,changed),ErrConflict)
		b:=s;b.AgentID="agent-b";must(t,l.ConfigureAgent(testContext,b,p))
		_,c:=hold(t,l,req(s,"one","model"))
		_,e=l.Reserve(testContext,req(b,"blocked","tool"));wantErr(t,e,ErrExhausted)
		dispatch(t,l,c,30);must(t,l.Finish(testContext,receipt(c,"completed",true)))
		_,e=l.Reserve(testContext,req(s,"agent-cap","judge"));wantErr(t,e,ErrExhausted)
		_,tool:=hold(t,l,req(s,"tool","tool"));dispatch(t,l,tool,30);must(t,l.Finish(testContext,receipt(tool,"completed",true)))
		_,e=l.Reserve(testContext,req(s,"agent-total","tool"));wantErr(t,e,ErrExhausted)
		_,judge:=hold(t,l,req(b,"judge","judge"));dispatch(t,l,judge,30);must(t,l.Finish(testContext,receipt(judge,"completed",true)))
		_,e=l.Reserve(testContext,req(b,"run-model","model"));wantErr(t,e,ErrExhausted)
		other:=createScope(t,db,"","",5);provision(t,l,other,policy(5,5,0,1,time.Hour))
		conflict:=req(other,"x","model");conflict.RequestID=c.RequestID
		_,e=l.Reserve(testContext,conflict);wantErr(t,e,ErrConflict)
		bad:=b;bad.ProjectID=other.ProjectID
		_,e=l.ReadUsage(testContext,bad);wantErr(t,e,ErrScope)
		_,e=db.Exec("UPDATE public.identities SET active=false WHERE project_id=$1 AND actor=$2",b.ProjectID,b.AgentID);must(t,e)
		_,e=l.Reserve(testContext,req(b,"inactive","tool"));wantErr(t,e,ErrScope)
	})
	t.Run("cancel, unknown usage and reconciliation",func(t *testing.T){
		s:=createScope(t,db,"","",5);provision(t,l,s,policy(5,5,0,1,time.Hour))
		_,cancelled:=hold(t,l,req(s,"cancel-before","model"));must(t,l.Release(testContext,cancelled))
		_,c:=hold(t,l,req(s,"timeout","model"));dispatch(t,l,c,30)
		wantErr(t,l.Release(testContext,c),ErrConflict)
		r:=receipt(c,"timed_out",false);must(t,l.Finish(testContext,r));must(t,l.Finish(testContext,r))
		u:=usage(t,l,s)
		if u.Counts.Total!=1||u.Counts.Indeterminate!=1||u.Counts.Active!=0||u.Tokens.Input!=nil||u.Tokens.Output!=nil{t.Fatal("unknown dispatch was refunded or fabricated")}
		bad:=r;bad.Outcome="failed";wantErr(t,l.Finish(testContext,bad),ErrConflict)
		actual:=receipt(c,"completed",true);actual.EvidenceRef="verified-receipt"
		in,out:=int64(8),int64(0);actual.Usage=Tokens{Input:&in,Output:&out}
		must(t,l.Finish(testContext,actual));must(t,l.Finish(testContext,actual))
		u=usage(t,l,s)
		if u.Counts.Total!=1||u.Counts.Settled!=1||u.Tokens.Input==nil||*u.Tokens.Input!=8||u.Tokens.Output==nil||*u.Tokens.Output!=0||u.Tokens.CachedInput!=nil{t.Fatal("reconciliation or nullable tokens invalid")}
		actual.Usage.Input=&out;wantErr(t,l.Finish(testContext,actual),ErrConflict)
	})
	t.Run("lease expiry and deadline",func(t *testing.T){
		s:=createScope(t,db,"","",3);provision(t,l,s,policy(3,3,0,1,time.Hour))
		_,c:=hold(t,l,req(s,"crash","model"));dispatch(t,l,c,1)
		time.Sleep(1200*time.Millisecond);must(t,l.Recover(testContext,runScope(s)))
		u:=usage(t,l,s)
		if u.Counts.Indeterminate!=1||u.Counts.Active!=1||u.Counts.Total!=1{t.Fatal("uncertain cleanup lost concurrency")}
		_,e:=l.Reserve(testContext,req(s,"blocked","model"));wantErr(t,e,ErrExhausted)
		must(t,l.Finish(testContext,receipt(c,"unknown",false)))
		_,after:=hold(t,l,req(s,"after-cleanup","model"));must(t,l.Release(testContext,after))
		d:=createScope(t,db,"","",2);provision(t,l,d,policy(2,2,0,1,2*time.Second))
		_,held:=hold(t,l,req(d,"expire","model"))
		time.Sleep(2200*time.Millisecond);must(t,l.Recover(testContext,runScope(d)))
		u=usage(t,l,d);if u.Counts.Total!=0||u.Counts.Released!=1{t.Fatal("never dispatched hold not released")}
		_,e=l.Dispatch(testContext,held,30);wantErr(t,e,ErrConflict)
		_,e=l.Reserve(testContext,req(d,"late","model"));wantErr(t,e,ErrDeadline)
	})
	t.Run("real authenticated transport",func(t *testing.T){
		s:=createScope(t,db,"","",1);provision(t,l,s,policy(1,1,0,1,time.Hour))
		h,e:=NewHandler(l,testToken);must(t,e)
		server:=httptest.NewServer(h);defer server.Close()
		g,e:=NewRemote(server.URL,testToken);must(t,e)
		_,c:=hold(t,g,req(s,"remote","judge"));dispatch(t,g,c,30)
		must(t,g.Finish(testContext,receipt(c,"completed",true)))
		if u:=usage(t,g,s);u.Counts.Total!=1{t.Fatal("transport did not persist")}
		_,e=g.Reserve(testContext,req(s,"exhausted","model"));wantErr(t,e,ErrExhausted)
	})
}
func TestQuotaPersistentWrite(t *testing.T){
	db:=testDB(t,"restart-write");l:=Ledger{DB:db}
	s:=createScope(t,db,restartProject,restartRun,2)
	provision(t,l,s,policy(2,2,0,1,time.Hour))
	_,c:=hold(t,l,req(s,"crash","judge"));dispatch(t,l,c,1)
}
func TestQuotaPersistentRead(t *testing.T){
	db:=testDB(t,"restart-read");l:=Ledger{DB:db}
	s:=Scope{ProjectID:restartProject,RunID:restartRun,AgentID:"judge"}
	time.Sleep(1200*time.Millisecond);must(t,l.Recover(testContext,runScope(s)))
	v,e:=l.Reserve(testContext,req(s,"crash","judge"));must(t,e)
	if !v.Replayed||v.State!="indeterminate"||v.LeaseToken!=""{t.Fatal("restart allowed redispatch")}
	u:=usage(t,l,s);if u.Counts.Total!=1||u.Counts.Active!=1||u.Counts.Indeterminate!=1{t.Fatal("lost durable accounting")}
	_,e=l.Reserve(testContext,req(s,"next","model"));wantErr(t,e,ErrExhausted)
}
func TestQuotaGatewaySeed(t *testing.T){
	db:=testDB(t,"gateway-seed");l:=Ledger{DB:db}
	s:=createScope(t,db,fixtureProject,fixtureRun,5)
	provision(t,l,s,policy(5,5,0,1,time.Hour))
}
func TestQuotaHTTPBoundary(t *testing.T){
	h,e:=NewHandler(Ledger{},testToken);must(t,e)
	s:=httptest.NewServer(h);defer s.Close()
	for _,tc:=range []struct{token,body string;status int}{
		{"","{}",401},
		{testToken,`{"project_id":"a","project_id":"b"}`,400},
		{testToken,`{"project_id":"a","unknown":"b"}`,400},
		{testToken,`{"project_id":"10000000-0000-4000-a000-000000000001","run_id":"20000000-0000-4000-a000-000000000002","agent_id":""}`,403},
	}{
		req,e:=http.NewRequest("POST",s.URL+prefix+"usage",bytes.NewBufferString(tc.body));must(t,e)
		req.Header.Set("Content-Type","application/json")
		if tc.token!=""{req.Header.Set("Authorization","Bearer "+tc.token)}
		res,e:=s.Client().Do(req);must(t,e)
		var out errorBody;must(t,json.NewDecoder(res.Body).Decode(&out));res.Body.Close()
		if res.StatusCode!=tc.status||out.Error==""||res.Header.Get("Cache-Control")!="no-store"{t.Fatalf("bad boundary %d %s",res.StatusCode,out.Error)}
	}
}
