package identity

import (
	"crypto/ed25519"
	"crypto/rand"
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

func TestSignedIdentityAndRedaction(t *testing.T){
	now:=time.Now().UTC().Truncate(time.Second)
	pub,priv,e:=ed25519.GenerateKey(rand.Reader);if e!=nil{t.Fatal(e)}
	tenant:=c.UUID("10000000-0000-4000-a000-000000000001")
	project:=c.UUID("10000000-0000-4000-a000-000000000002")
	cl,e:=NewClaims(tenant,project,"buyer",1,now,time.Minute);if e!=nil{t.Fatal(e)}
	token,e:=Sign(priv,cl,now);if e!=nil{t.Fatal(e)}
	got,e:=Verify(pub,token,now);if e!=nil||got!=cl{t.Fatal("valid signature failed")}
	other,_,e:=ed25519.GenerateKey(rand.Reader);if e!=nil{t.Fatal(e)}
	for _,s:=range []Secret{{},{token.value+"."},{token.value+"A"},{strings.Repeat("a",4097)}}{
		if _,e=Verify(pub,s,now);e==nil{t.Fatal("invalid signature accepted")}
	}
	if _,e=Verify(other,token,now);e==nil{t.Fatal("wrong key accepted")}
	if _,e=Verify(pub,token,now.Add(time.Minute));e==nil{t.Fatal("expired assertion accepted")}
	bad:=cl;bad.Issuer="wrong";if _,e=Sign(priv,bad,now);e==nil{t.Fatal("wrong issuer")}
	bad=cl;bad.Audience="other";if _,e=Sign(priv,bad,now);e==nil{t.Fatal("wrong audience")}
	bad=cl;bad.Subject="";if _,e=Sign(priv,bad,now);e==nil{t.Fatal("missing subject")}
	if _,e=NewClaims(tenant,project,"buyer",1,now,MaxTTL+time.Second);e==nil{t.Fatal("overlong assertion")}
	handle,_,e:=newHandle();if e!=nil{t.Fatal(e)}
	for _,s:=range []Secret{token,handle}{
		b,e:=json.Marshal(struct{Credential Secret}{s});if e!=nil{t.Fatal(e)}
		if strings.Contains(string(b),s.value)||strings.Contains(fmt.Sprintf("%v %+v %#v %s %q",s,s,s,s,s),s.value){
			t.Fatal("secret leaked to serialized response or formatting")
		}
	}
}
