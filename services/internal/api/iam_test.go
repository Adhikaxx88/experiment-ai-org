package api

import (
	"database/sql"
	"errors"
	"net/http/httptest"
	"os"
	"testing"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
	_ "github.com/lib/pq"
)

func TestIAMSession(t *testing.T) {
	nonce := os.Getenv("NUSA_T09_TEST_NONCE")
	if nonce == "" { t.Skip("requires disposable T09 fixture") }
	if len(nonce)<24 || os.Getenv("PGDATABASE")!="nusa" || os.Getenv("PGHOST")!="postgres" { t.Fatal("unsafe fixture configuration") }
	db,err:=sql.Open("postgres","sslmode=disable connect_timeout=2")
	if err!=nil {t.Fatal(err)}
	defer db.Close()
	var got string
	if err=db.QueryRow("SELECT nonce FROM public.t07_test_cluster").Scan(&got);err!=nil||got!=nonce {t.Fatal("not a disposable fixture")}
	project:=c.UUID("19000000-0000-4000-a000-000000000001")
	tenant:=c.UUID("19000000-0000-4000-a000-000000000002")
	// The preceding IAM test provisions the enrolled project/owner. Use the
	// actual T04 session map and active() check, not an invented IAM login.
	g:=grant{Project:project,Actor:"owner",Role:"approver"}
	s:=&server{Store:store.Store{DB:db},sessions:map[string]session{"synthetic-session-digest":{grant:g,until:time.Now().Add(time.Minute)}}}
	r:=&request{Request:httptest.NewRequest("GET","/",nil),token:"synthetic-session-digest"}
	p,e:=s.iamPrincipal(r)
	if e!=nil||p.Tenant!=tenant||p.Project!=project||p.Actor!="owner"{t.Fatal("valid session not reused")}
	tx,e:=db.BeginTx(r.Context(),nil);if e!=nil{t.Fatal(e)}
	e=s.checkIAMApprover(r,tx);tx.Rollback()
	if e!=nil{t.Fatal("approved member denied")}
	_,e=db.Exec("UPDATE public.iam_humans SET active=false WHERE project_id=$1 AND actor='owner'",project)
	if e!=nil{t.Fatal(e)}
	if _,e=s.iamPrincipal(r);!errors.Is(e,denied){t.Fatal("revoked human accepted")}
	tx,e=db.BeginTx(r.Context(),nil);if e!=nil{t.Fatal(e)}
	e=s.checkIAMApprover(r,tx);tx.Rollback()
	if !errors.Is(e,denied){t.Fatal("revoked approver accepted")}
	s.sessions[r.token]=session{grant:g,until:time.Now().Add(-time.Second)}
	if _,e=s.iamPrincipal(r);!errors.Is(e,unauthorized){t.Fatal("expired T04 session accepted")}
	t.Log("PASS T09 current human membership and T04 session reuse")
}
