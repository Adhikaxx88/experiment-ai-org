package identity

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strings"
	"sync"
	"testing"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/policy"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
	_ "github.com/lib/pq"
)
const project c.UUID="19000000-0000-4000-a000-000000000001"
const tenant c.UUID="19000000-0000-4000-a000-000000000002"
const resource c.Key="store.approved.simulation"
const tool c.Key="create_order"
const fixturePolicy=`{"schema_version":"1.0","version":"iam-test-v1","default_decision":"DENY",
"risk_autonomy":{"routine":"ALLOW","exploratory":"ALLOW","consequential":"ALLOW","strategic":"REQUIRE_APPROVAL"},
"rules":[{"id":"low","subject":{"role":"procurement"},"action":"create_order","resource":"store.approved.simulation",
"condition":{"currency":"USD","min_amount_cents":0,"max_amount_cents":50000,"risks":["routine","consequential","strategic"]},
"decision":"ALLOW","obligations":["verify_receipt"]},
{"id":"hold","subject":{"role":"procurement"},"action":"create_order","resource":"store.approved.simulation",
"condition":{"currency":"USD","min_amount_cents":50001,"max_amount_cents":90000,"risks":["routine","consequential","strategic"]},
"decision":"REQUIRE_APPROVAL","obligations":["verify_receipt"]}]}`

func must(t *testing.T,e error){t.Helper();if e!=nil{t.Fatal(e)}}
func denied(t *testing.T,e error){t.Helper();if !errors.Is(e,ErrDenied){t.Fatalf("expected deny, got %v",e)}}
func wire(t *testing.T,v any)[]byte{t.Helper();b,e:=json.Marshal(v);must(t,e);return b}
func fixtureDB(t *testing.T)*sql.DB{
	t.Helper()
	nonce:=os.Getenv("NUSA_T09_TEST_NONCE")
	if nonce==""{t.Skip("use python scripts/check_t09.py for isolated PostgreSQL acceptance")}
	if len(nonce)<24||os.Getenv("PGDATABASE")!="nusa"||os.Getenv("PGHOST")!="postgres"{t.Fatal("unsafe fixture configuration")}
	db,e:=sql.Open("postgres","sslmode=disable connect_timeout=2");must(t,e);t.Cleanup(func(){db.Close()})
	var got string
	if e=db.QueryRow("SELECT nonce FROM public.t07_test_cluster").Scan(&got);e!=nil||got!=nonce{t.Fatal("not a disposable fixture")}
	db.SetMaxOpenConns(12);return db
}
func exec(t *testing.T,db *sql.DB,q string,args ...any){t.Helper();_,e:=db.Exec(q,args...);must(t,e)}
func actorKey(t *testing.T,db *sql.DB,actor c.Key,version int64,active bool)(ed25519.PrivateKey,Secret){
	t.Helper();pub,priv,e:=ed25519.GenerateKey(rand.Reader);must(t,e)
	exec(t,db,"INSERT INTO public.iam_keys(project_id,actor,version,public_key,active) VALUES($1,$2,$3,$4,$5)",project,actor,version,[]byte(pub),active)
	now:=time.Now();cl,e:=NewClaims(tenant,project,actor,version,now,4*time.Minute);must(t,e)
	token,e:=Sign(priv,cl,now);must(t,e);return priv,token
}
func addGrant(t *testing.T,db *sql.DB,run c.UUID,actor c.Key,amount int64,delegable bool,parent any,expiry time.Time)c.UUID{
	t.Helper();var id c.UUID
	e:=db.QueryRow(`INSERT INTO public.iam_grants(project_id,run_id,actor,agent_version,tool_id,tool_version,resource_id,resource_version,
	data_class,max_cents,delegable,parent_id,expires_at) VALUES($1,$2,$3,1,$4,1,$5,1,'internal',$6,$7,$8,$9) RETURNING grant_id`,
	project,run,actor,tool,resource,amount,delegable,parent,expiry).Scan(&id);must(t,e);return id
}
func action(t *testing.T,db *sql.DB,run,task c.UUID,actor,whichTool,whichResource c.Key,amount int64,name c.Key)c.UUID{
	t.Helper();st:=store.Store{DB:db}
	a:=c.ActionRequest{SchemaVersion:c.Version1_0,RunID:run,TaskID:task,Actor:actor,Tool:whichTool,Resource:whichResource,
		Args:c.Arguments{InputRefs:[]c.Key{"synthetic-quote"},AmountCents:amount},IdempotencyKey:name}
	id,e:=st.Request(context.Background(),store.Principal{Project:project,Actor:actor},wire(t,a));must(t,e);return id
}
func input(actionID,grant c.UUID,amount int64)Input{
	remaining:=int64(90000)
	return Input{Request:registry.Request{ActionID:actionID,GrantID:grant,
		Versions:registry.Versions{Agent:1,Tool:1,Model:1,Resource:1},QuotedAmountCents:&amount},RemainingBusinessCents:&remaining}
}
func persistDecision(t *testing.T,s Service,assertion Secret,in Input){
	t.Helper();ctx:=context.Background()
	snap,e:=s.Authorize(ctx,assertion,in);must(t,e);yes:=true
	d,e:=s.Policy.Evaluate(snap.ActionID,snap.Raw,policy.Context{ProjectID:snap.Scope.Project,RunID:snap.Action.RunID,TaskID:snap.Action.TaskID,
		Actor:snap.Scope.Actor,Role:snap.Role,Tool:snap.Action.Tool,Resource:snap.Action.Resource,
		RegistryApproved:&yes,TaskReady:&yes,RunStatus:c.RunStatusRunning,PolicyVersion:s.Policy.Version(),PolicySHA256:s.Policy.Digest(),
		Risk:snap.Risk,ScopeResources:snap.Case.Scope.Resources,Currency:"USD",
		QuotedAmountCents:in.QuotedAmountCents,RemainingBusinessCents:in.RemainingBusinessCents});must(t,e)
	if d.Verdict==c.VerdictDeny{t.Fatal("fixture policy denied")}
	must(t,(store.Store{DB:s.DB}).Decide(ctx,project,snap.Action.RunID,wire(t,d)))
}
func TestIAMPostgreSQL(t *testing.T){
	db:=fixtureDB(t);ctx:=context.Background()
	exec(t,db,"INSERT INTO public.projects(id,name) VALUES($1,'iam-synthetic')",project)
	exec(t,db,"INSERT INTO public.iam_projects(project_id,tenant_id) VALUES($1,$2)",project,tenant)
	exec(t,db,`INSERT INTO public.identities(project_id,actor,human_owner,active) VALUES
	($1,'owner','owner',true),($1,'buyer','owner',true),($1,'helper','owner',true),($1,'reader','owner',true),($1,'unknown','owner',true)`,project)
	exec(t,db,"INSERT INTO public.iam_humans(project_id,actor,role,active) VALUES($1,'owner','approver',true)",project)
	exec(t,db,`INSERT INTO public.iam_models(project_id,alias,version,provider,native_model,capabilities,approved)
	VALUES($1,'small',1,'codex','fake-codex',ARRAY['orders'],true)`,project)
	exec(t,db,`INSERT INTO public.iam_agents(project_id,actor,version,owner_id,role,model_alias,model_version,capabilities,approved)
	VALUES($1,'buyer',1,'owner','procurement','small',1,ARRAY['orders'],true),
	($1,'helper',1,'owner','procurement','small',1,ARRAY['orders'],true),
	($1,'reader',1,'owner','read_only','small',1,ARRAY['orders'],true)`,project)
	exec(t,db,`INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved)
	VALUES($1,$2,1,ARRAY['procurement'],'orders','consequential','{"contract":"ActionRequest","version":"1.0"}',true)`,project,tool)
	exec(t,db,`INSERT INTO public.iam_resources(project_id,resource_id,version,data_class,approved)
	VALUES($1,$2,1,'internal',true),($1,'store.other',1,'restricted',true)`,project,resource)
	priv,token:=actorKey(t,db,"buyer",1,true)
	_,helperToken:=actorKey(t,db,"helper",1,true)
	_,readerToken:=actorKey(t,db,"reader",1,true)
	_,unknownToken:=actorKey(t,db,"unknown",1,true)
	cat,e:=registry.NewCatalog(`{"small":"fake-codex"}`);must(t,e)
	engine,e:=policy.Load([]byte(fixturePolicy));must(t,e)
	s:=Service{DB:db,Catalog:cat,Policy:engine}
	exec(t,db,"INSERT INTO public.policy_versions(project_id,version,digest) VALUES($1,$2,decode($3,'hex'))",project,engine.Version(),engine.Digest())
	st:=store.Store{DB:db}
	inCase:=c.Case{SchemaVersion:c.Version1_0,CaseID:"iam-fixture",Goal:"Synthetic action only",Domain:"customer_ops",Owner:"owner",Risk:c.RiskConsequential,
		Scope:c.Scope{Project:project,Resources:[]c.Key{resource,"store.other"}},InputRefs:[]c.Key{"synthetic-quote"},
		Limits:c.Limits{BusinessCents:90000,MaxRequests:20},SuccessCriteria:[]c.Text{"fake tool only"},Evidence:[]c.Key{"receipt"}}
	run,e:=st.CreateRun(ctx,store.Principal{Project:project,Actor:"owner"},"iam-run","fixture-v1",wire(t,inCase));must(t,e)
	current,e:=st.Run(ctx,project,run);must(t,e);must(t,st.Transition(ctx,project,run,current.StateVersion,c.RunStatusRunning))
	task,e:=randomID();must(t,e)
	must(t,st.AddTask(ctx,project,wire(t,c.Task{SchemaVersion:c.Version1_0,TaskID:task,RunID:run,Objective:"Synthetic test",DoneWhen:[]c.Text{"no dispatch"},
		DependsOn:[]c.UUID{},Capability:"orders",Workspace:"mock",AttemptLimit:2})))
	expiry:=time.Now().Add(3*time.Minute)
	parent:=addGrant(t,db,run,"buyer",50000,true,nil,expiry)
	reader:=addGrant(t,db,run,"reader",50000,false,nil,expiry)
	id:=action(t,db,run,task,"buyer",tool,resource,40000,"base")
	in:=input(id,parent,40000)
	if _,e=s.Authorize(ctx,token,in);e!=nil{t.Fatal(e)}
	t.Run("unknown assets and wrong role",func(t *testing.T){
		badTool:=input(action(t,db,run,task,"buyer","missing-tool",resource,40000,"bad-tool"),parent,40000)
		_,e:=s.Authorize(ctx,token,badTool);denied(t,e)
		badResource:=input(action(t,db,run,task,"buyer",tool,"store.other",40000,"bad-resource"),parent,40000)
		_,e=s.Authorize(ctx,token,badResource);denied(t,e)
		badRole:=input(action(t,db,run,task,"reader",tool,resource,40000,"bad-role"),reader,40000)
		_,e=s.Authorize(ctx,readerToken,badRole);denied(t,e)
		unknown:=input(action(t,db,run,task,"unknown",tool,resource,40000,"unknown-agent"),parent,40000)
		_,e=s.Authorize(ctx,unknownToken,unknown);denied(t,e)
		wrong:=in;wrong.Versions.Tool=2;_,e=s.Authorize(ctx,token,wrong);denied(t,e)
		quote:=int64(39999);wrong=in;wrong.QuotedAmountCents=&quote;_,e=s.Authorize(ctx,token,wrong);denied(t,e)
		otherCat,e:=registry.NewCatalog(`{"small":"different-native"}`);must(t,e)
		other:=s;other.Catalog=otherCat;_,e=other.Authorize(ctx,token,in);denied(t,e)
	})
	t.Run("tenant and project isolation",func(t *testing.T){
		now:=time.Now()
		for _,scope:=range [][2]c.UUID{{"29000000-0000-4000-a000-000000000001",project},{tenant,"29000000-0000-4000-a000-000000000002"}}{
			cl,e:=NewClaims(scope[0],scope[1],"buyer",1,now,time.Minute);must(t,e)
			bad,e:=Sign(priv,cl,now);must(t,e);_,e=s.Authorize(ctx,bad,in);denied(t,e)
		}
		_,e:=s.Authorize(ctx,helperToken,in);denied(t,e)
	})
	t.Run("delegation cannot expand or re-delegate",func(t *testing.T){
		until:=time.Now().Add(time.Minute)
		_,e:=s.Delegate(ctx,token,in,"helper",1,50001,until);denied(t,e)
		_,e=s.Delegate(ctx,token,in,"reader",1,30000,until);denied(t,e)
		_,e=s.Delegate(ctx,token,in,"helper",1,30000,expiry.Add(time.Second));denied(t,e)
		g,e:=s.Delegate(ctx,token,in,"helper",1,30000,until);must(t,e)
		h:=input(action(t,db,run,task,"helper",tool,resource,20000,"helper-good"),g,20000)
		_,e=s.Authorize(ctx,helperToken,h);must(t,e)
		_,e=s.Delegate(ctx,helperToken,h,"buyer",1,10000,until);denied(t,e)
		over:=input(action(t,db,run,task,"helper",tool,resource,40000,"helper-over"),g,40000)
		_,e=s.Authorize(ctx,helperToken,over);denied(t,e)
		// A malformed operator-imported child grant must also fail at use.
		malformed:=addGrant(t,db,run,"helper",60000,false,parent,until)
		over.GrantID=malformed;_,e=s.Authorize(ctx,helperToken,over);denied(t,e)
	})
	t.Run("policy binding and credentials",func(t *testing.T){
		_,e:=s.Issue(ctx,token,in,time.Minute);denied(t,e)
		persistDecision(t,s,token,in)
		h,e:=s.Issue(ctx,token,in,time.Minute);must(t,e)
		_,e=s.Issue(ctx,token,in,time.Minute);denied(t,e)
		_,e=s.Use(ctx,token,in,h);must(t,e)
		// Two concurrent rotations cannot both retain a valid handle.
		type rot struct{h Secret;e error};results:=make(chan rot,2);var wg sync.WaitGroup
		for i:=0;i<2;i++{wg.Add(1);go func(){defer wg.Done();v,e:=s.Rotate(ctx,token,in,h,30*time.Second);results<-rot{v,e}}()}
		wg.Wait();close(results);var next Secret;n:=0
		for r:=range results{if r.e==nil{next=r.h;n++}}
		if n!=1{t.Fatal("rotation was not atomic")}
		_,e=s.Use(ctx,token,in,h);denied(t,e)
		_,e=s.Use(ctx,token,in,next);must(t,e)
		var data string
		must(t,db.QueryRow("SELECT coalesce(jsonb_agg(to_jsonb(e))::text,'') FROM public.iam_events e").Scan(&data))
		for _,v:=range []Secret{token,h,next}{
			if strings.Contains(data,v.value)||strings.Contains(fmt.Sprintf("%#v",v),v.value){t.Fatal("credential leaked")}
		}
		must(t,s.Revoke(ctx,token,in,next))
		_,e=s.Use(ctx,token,in,next);denied(t,e)
		h,e=s.Issue(ctx,token,in,time.Second);must(t,e)
		time.Sleep(1200*time.Millisecond)
		_,e=s.Use(ctx,token,in,h);denied(t,e)
		must(t,s.Revoke(ctx,token,in,h))
	})
	t.Run("approval HOLD and audited binding",func(t *testing.T){
		holdGrant:=addGrant(t,db,run,"buyer",90000,false,nil,expiry)
		hold:=input(action(t,db,run,task,"buyer",tool,resource,80000,"hold"),holdGrant,80000)
		persistDecision(t,s,token,hold)
		_,e:=s.Issue(ctx,token,hold,time.Minute);denied(t,e)
		// Simulate T04 approval on the isolated DB only; T03 trigger writes the
		// actual audit event. No adapter call or business effect is executed.
		exec(t,db,"UPDATE public.approvals SET status='APPROVED' WHERE action_id=$1",hold.ActionID)
		cur,e:=st.Run(ctx,project,run);must(t,e);must(t,st.Transition(ctx,project,run,cur.StateVersion,c.RunStatusRunning))
		h,e:=s.Issue(ctx,token,hold,time.Minute);must(t,e)
		_,e=s.Use(ctx,token,hold,h);must(t,e)
		must(t,s.Revoke(ctx,token,hold,h))
	})
	t.Run("revocation, key rotation and registry retirement",func(t *testing.T){
		// Parent revocation invalidates previously issued child grant.
		var g c.UUID;must(t,db.QueryRow("SELECT grant_id FROM public.iam_grants WHERE parent_id=$1 AND max_cents=30000 LIMIT 1",parent).Scan(&g))
		var childAction c.UUID;must(t,db.QueryRow("SELECT id FROM public.action_requests WHERE run_id=$1 AND request_key='helper-good'",run).Scan(&childAction))
		exec(t,db,"UPDATE public.iam_grants SET revoked_at=clock_timestamp() WHERE grant_id=$1",parent)
		_,e:=s.Authorize(ctx,helperToken,input(childAction,g,20000));denied(t,e)
		replacement:=addGrant(t,db,run,"buyer",50000,false,nil,expiry);in.GrantID=replacement
		_,e=s.Authorize(ctx,token,in);must(t,e)
		must(t,s.RevokeAssertion(ctx,token));_,e=s.Authorize(ctx,token,in);denied(t,e)
		_,rotated:=actorKey(t,db,"buyer",2,true)
		_,e=s.Authorize(ctx,rotated,in);must(t,e)
		now:=time.Now();oldClaim,e:=NewClaims(tenant,project,"buyer",1,now,time.Minute);must(t,e)
		old,e:=Sign(priv,oldClaim,now);must(t,e);_,e=s.Authorize(ctx,old,in);denied(t,e)
		exec(t,db,`INSERT INTO public.iam_tools(project_id,tool_id,version,roles,capability,risk,input_schema,approved)
		VALUES($1,$2,2,ARRAY['procurement'],'orders','consequential','{"contract":"ActionRequest","version":"1.0"}',false)`,project,tool)
		_,e=s.Authorize(ctx,rotated,in);denied(t,e)
	})
	var allows,denials,leaks int
	must(t,db.QueryRow("SELECT count(*) FILTER (WHERE allowed),count(*) FILTER (WHERE NOT allowed),count(*) FILTER (WHERE trace_id IS NULL) FROM public.iam_events").Scan(&allows,&denials,&leaks))
	if allows<10||denials<10||leaks!=0{t.Fatal("authorization evidence incomplete")}
	if _,e=db.Exec("UPDATE public.iam_events SET reason='ok'");e==nil{t.Fatal("mutable audit history")}
	t.Log("PASS T09 persistent registry, policy-bound credentials, delegation, revocation, audit and isolation")
}
