// Package identity is the internal IAM boundary. It does not dispatch actions
// or expose credentials through an HTTP endpoint.
package identity

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
)

var (
	ErrDenied = errors.New("authorization denied")
	ErrUnavailable = errors.New("authorization unavailable")
	keyFormat = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
	uuidFormat = regexp.MustCompile("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
)
const Issuer = "nusa-identity"
const Audience = "nusa-broker"
const MaxTTL = 5*time.Minute

// Secret must remain at the trusted issuer/Broker transport boundary. Generic
// JSON, text and fmt formatting intentionally never return the bearer value.
type Secret struct { value string }
func SecretFromTransport(value string) Secret { return Secret{value:value} }
func (s Secret) TransportValue() string { return s.value }
func (Secret) String() string { return "[redacted]" }
func (Secret) GoString() string { return "[redacted]" }
func (Secret) Format(f fmt.State, _ rune) { _,_=f.Write([]byte("[redacted]")) }
func (Secret) MarshalJSON() ([]byte,error) { return []byte("null"),nil }
func (Secret) MarshalText() ([]byte,error) { return []byte("[redacted]"),nil }

type Claims struct {
	Issuer string `json:"iss"`
	Audience string `json:"aud"`
	Tenant c.UUID `json:"tenant"`
	Project c.UUID `json:"project"`
	Subject c.Key `json:"sub"`
	KeyVersion int64 `json:"key_version"`
	AssertionID c.UUID `json:"jti"`
	IssuedAt int64 `json:"iat"`
	ExpiresAt int64 `json:"exp"`
}
func uuid(v c.UUID) bool { return uuidFormat.MatchString(string(v)) }
func (cl Claims) valid(now time.Time) bool {
	n:=now.Unix()
	return cl.Issuer==Issuer && cl.Audience==Audience && uuid(cl.Tenant) && uuid(cl.Project) &&
		keyFormat.MatchString(string(cl.Subject)) && cl.KeyVersion>0 && uuid(cl.AssertionID) &&
		cl.IssuedAt>0 && cl.IssuedAt<=n && cl.ExpiresAt>n &&
		cl.ExpiresAt-cl.IssuedAt<=int64(MaxTTL/time.Second)
}
func randomID() (c.UUID,error) {
	var b [16]byte
	if _,err:=rand.Read(b[:]);err!=nil{return "",ErrUnavailable}
	b[6]=(b[6]&0x0f)|0x40; b[8]=(b[8]&0x3f)|0x80
	h:=hex.EncodeToString(b[:]);return c.UUID(h[:8]+"-"+h[8:12]+"-"+h[12:16]+"-"+h[16:20]+"-"+h[20:]),nil
}
// Sign is an issuer-side helper. The private key is never persisted here, and
// the caller must load it only from its trusted local secret store.
func Sign(private ed25519.PrivateKey, cl Claims, now time.Time) (Secret,error) {
	if len(private)!=ed25519.PrivateKeySize || !cl.valid(now) {return Secret{},ErrDenied}
	data,err:=json.Marshal(cl);if err!=nil{return Secret{},ErrDenied}
	return Secret{base64.RawURLEncoding.EncodeToString(data)+"."+base64.RawURLEncoding.EncodeToString(ed25519.Sign(private,data))},nil
}
func NewClaims(tenant,project c.UUID, actor c.Key, keyVersion int64, now time.Time, ttl time.Duration) (Claims,error) {
	id,err:=randomID();if err!=nil{return Claims{},err}
	cl:=Claims{Issuer:Issuer,Audience:Audience,Tenant:tenant,Project:project,Subject:actor,KeyVersion:keyVersion,
		AssertionID:id,IssuedAt:now.Unix(),ExpiresAt:now.Add(ttl).Unix()}
	if ttl<=0||ttl>MaxTTL||!cl.valid(now){return Claims{},ErrDenied};return cl,nil
}
func parseAssertion(secret Secret) (Claims,[]byte,[]byte,error) {
	var cl Claims
	if len(secret.value)==0 || len(secret.value)>4096 {return cl,nil,nil,ErrDenied}
	p:=strings.Split(secret.value,".")
	if len(p)!=2{return cl,nil,nil,ErrDenied}
	encoding:=base64.RawURLEncoding.Strict()
	data,e:=encoding.DecodeString(p[0]); if e!=nil{return cl,nil,nil,ErrDenied}
	sig,e:=encoding.DecodeString(p[1]);if e!=nil||len(sig)!=ed25519.SignatureSize{return cl,nil,nil,ErrDenied}
	if json.Unmarshal(data,&cl)!=nil{return cl,nil,nil,ErrDenied}
	canonical,e:=json.Marshal(cl)
	// Reject unknown, duplicate, differently-cased or noncanonical fields.
	if e!=nil||!bytes.Equal(data,canonical)||encoding.EncodeToString(data)!=p[0]||encoding.EncodeToString(sig)!=p[1]{
		return Claims{},nil,nil,ErrDenied
	}
	return cl,data,sig,nil
}
func Verify(public ed25519.PublicKey, secret Secret, now time.Time) (Claims,error) {
	cl,data,sig,e:=parseAssertion(secret)
	if e!=nil||!cl.valid(now)||len(public)!=ed25519.PublicKeySize||!ed25519.Verify(public,data,sig){
		return Claims{},ErrDenied
	}
	return cl,nil
}
func authenticate(ctx context.Context, tx *sql.Tx, secret Secret) (Claims,error) {
	cl,_,_,e:=parseAssertion(secret)
	if e!=nil||!cl.valid(time.Now()){return Claims{},ErrDenied}
	var pub []byte
	var now time.Time
	e=tx.QueryRowContext(ctx,`SELECT k.public_key,clock_timestamp() FROM public.iam_keys k
	JOIN public.iam_projects p ON p.project_id=k.project_id
	JOIN public.identities i ON i.project_id=k.project_id AND i.actor=k.actor AND i.active
	WHERE p.tenant_id=$1 AND k.project_id=$2 AND k.actor=$3 AND k.version=$4 AND k.active
	AND k.version=(SELECT max(v.version) FROM public.iam_keys v WHERE v.project_id=k.project_id AND v.actor=k.actor)
	AND NOT EXISTS(SELECT FROM public.iam_revocations rev WHERE rev.project_id=k.project_id
	AND rev.actor=k.actor AND rev.assertion_id=$5)`,cl.Tenant,cl.Project,cl.Subject,cl.KeyVersion,cl.AssertionID).Scan(&pub,&now)
	if errors.Is(e,sql.ErrNoRows){return Claims{},ErrDenied}
	if e!=nil{return Claims{},ErrUnavailable}
	return Verify(ed25519.PublicKey(pub),secret,now)
}
