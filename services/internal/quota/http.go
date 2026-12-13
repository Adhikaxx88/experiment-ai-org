package quota

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

// Gate is the trusted call-unit boundary. Only Broker owns a Ledger/DB.
// The provider gateway uses Remote; no model process receives its token.
type Gate interface {
	Reserve(context.Context, ReserveRequest) (Reservation, error)
	Dispatch(context.Context, Claim, int) (Reservation, error)
	Release(context.Context, Claim) error
	Finish(context.Context, Receipt) error
	ReadUsage(context.Context, Scope) (Usage, error)
}

var serviceToken = regexp.MustCompile(`^[!-~]{32,256}$`)
var ErrUnavailable = errors.New("quota store unavailable")

func ReadToken(path string) (string, error) {
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() { return "", ErrInvalid }
	f, err := os.Open(path)
	if err != nil { return "", ErrInvalid }
	defer f.Close()
	b, err := io.ReadAll(io.LimitReader(f, 259))
	if err != nil || len(b) > 258 { return "", ErrInvalid }
	token := strings.TrimRight(string(b), "\r\n")
	if !serviceToken.MatchString(token) { return "", ErrInvalid }
	return token, nil
}

type errorBody struct { Error string `json:"error"` }
func Status(err error) (int, string) {
	switch {
	case errors.Is(err, ErrInvalid): return 400, "quota_invalid"
	case errors.Is(err, ErrScope): return 403, "quota_scope"
	case errors.Is(err, ErrConflict): return 409, "quota_conflict"
	case errors.Is(err, ErrExhausted): return 429, "quota_exhausted"
	case errors.Is(err, ErrDeadline): return 409, "quota_deadline"
	case errors.Is(err, ErrState): return 409, "quota_run_state"
	default: return 503, "quota_unavailable"
	}
}
func fromCode(code string) error {
	switch code {
	case "quota_invalid": return ErrInvalid
	case "quota_scope": return ErrScope
	case "quota_conflict": return ErrConflict
	case "quota_exhausted": return ErrExhausted
	case "quota_deadline": return ErrDeadline
	case "quota_run_state": return ErrState
	default: return ErrUnavailable
	}
}
type dispatchRequest struct {
	Claim
	LeaseSeconds int `json:"lease_seconds"`
}
type ack struct { OK bool `json:"ok"` }
const prefix = "/internal/v1/quota/"

// Decode one bounded JSON object, without duplicate keys, unknown fields,
// excessive depth, or trailing values. No raw errors leave this boundary.
func decode(data []byte, v any) bool {
	if !utf8.Valid(data) { return false }
	d := json.NewDecoder(bytes.NewReader(data))
	d.UseNumber()
	var walk func(int) bool
	walk = func(depth int) bool {
		if depth > 32 { return false }
		t, e := d.Token()
		if e != nil { return false }
		switch t {
		case json.Delim('{'):
			seen := map[string]bool{}
			for d.More() {
				k, e := d.Token()
				s, ok := k.(string)
				if e != nil || !ok || seen[s] { return false }
				seen[s] = true
				if !walk(depth+1) { return false }
			}
			end,e := d.Token()
			return e == nil && end == json.Delim('}')
		case json.Delim('['):
			for d.More() { if !walk(depth+1) { return false } }
			end,e := d.Token()
			return e == nil && end == json.Delim(']')
		case json.Delim('}'), json.Delim(']'): return false
		default: return true
		}
	}
	data = bytes.TrimSpace(data)
	if len(data) == 0 || data[0] != '{' || !walk(0) { return false }
	if _, e := d.Token(); e != io.EOF { return false }
	d = json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	return d.Decode(v) == nil
}
func jsonReply(w http.ResponseWriter,n int,v any) {
	w.Header().Set("Content-Type","application/json")
	w.Header().Set("Cache-Control","no-store")
	w.WriteHeader(n)
	_ = json.NewEncoder(w).Encode(v)
}
func replyError(w http.ResponseWriter,err error) {
	status, code := Status(err)
	jsonReply(w,status,errorBody{code})
}

// Handler exposes no policy provisioning or raw SQL. It accepts only the
// internal credential shared by the trusted gateway and broker.
func NewHandler(g Gate, token string) (http.Handler,error) {
	if g == nil || !serviceToken.MatchString(token) { return nil,ErrInvalid }
	expected := sha256.Sum256([]byte("Bearer "+token))
	return http.HandlerFunc(func(w http.ResponseWriter,r *http.Request) {
		auth := sha256.Sum256([]byte(r.Header.Get("Authorization")))
		if len(r.Header.Values("Authorization")) != 1 || subtle.ConstantTimeCompare(auth[:],expected[:]) != 1 {
			jsonReply(w,401,errorBody{"unauthorized"})
			return
		}
		if r.Method != "POST" || r.URL.RawQuery != "" {
			jsonReply(w,404,errorBody{"not_found"})
			return
		}
		media,_,err := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if err != nil || media != "application/json" { replyError(w,ErrInvalid);return }
		body,err := io.ReadAll(http.MaxBytesReader(w,r.Body,16384))
		if err != nil { replyError(w,ErrInvalid);return }
		ctx,cancel := context.WithTimeout(r.Context(),3*time.Second)
		defer cancel()
		var result any
		switch r.URL.Path {
		case prefix+"reserve":
			var v ReserveRequest
			if !decode(body,&v) { replyError(w,ErrInvalid);return }
			result,err = g.Reserve(ctx,v)
		case prefix+"dispatch":
			var v dispatchRequest
			if !decode(body,&v) { replyError(w,ErrInvalid);return }
			result,err = g.Dispatch(ctx,v.Claim,v.LeaseSeconds)
		case prefix+"release":
			var v Claim
			if !decode(body,&v) { replyError(w,ErrInvalid);return }
			err = g.Release(ctx,v)
			result = ack{true}
		case prefix+"finish":
			var v Receipt
			if !decode(body,&v) { replyError(w,ErrInvalid);return }
			err = g.Finish(ctx,v)
			result = ack{true}
		case prefix+"usage":
			var v Scope
			if !decode(body,&v) { replyError(w,ErrInvalid);return }
			result,err = g.ReadUsage(ctx,v)
		default: jsonReply(w,404,errorBody{"not_found"});return
		}
		if err != nil { replyError(w,err);return }
		jsonReply(w,200,result)
	}),nil
}

type Remote struct { base,token string; http *http.Client }
func NewRemote(base, token string) (*Remote,error) {
	u,err := url.Parse(base)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" || u.User != nil ||
		(u.Path != "" && u.Path != "/") || u.RawQuery != "" || u.Fragment != "" || !serviceToken.MatchString(token) {
		return nil,ErrInvalid
	}
	return &Remote{base:strings.TrimSuffix(base,"/"),token:token,http:&http.Client{
		Timeout:4*time.Second,
		Transport:&http.Transport{IdleConnTimeout:30*time.Second,MaxIdleConnsPerHost:2},
		CheckRedirect:func(*http.Request,[]*http.Request)error{return http.ErrUseLastResponse},
	}},nil
}
func (c *Remote) call(ctx context.Context,route string,in,out any)error {
	b,err := json.Marshal(in)
	if err != nil { return ErrInvalid }
	r,err := http.NewRequestWithContext(ctx,"POST",c.base+prefix+route,bytes.NewReader(b))
	if err != nil { return ErrInvalid }
	r.Header.Set("Content-Type","application/json")
	r.Header.Set("Authorization","Bearer "+c.token)
	resp,err := c.http.Do(r)
	if err != nil { return ErrUnavailable }
	defer resp.Body.Close()
	data,err := io.ReadAll(io.LimitReader(resp.Body,65537))
	if err != nil || len(data)>65536 { return ErrUnavailable }
	if resp.StatusCode != 200 {
		var e errorBody
		if !decode(data,&e) { return ErrUnavailable }
		v := fromCode(e.Error)
		status,_ := Status(v)
		if status != resp.StatusCode { return ErrUnavailable }
		return v
	}
	if !decode(data,out) { return ErrUnavailable }
	return nil
}
func reservationValid(v Reservation) bool {
	return uuid.MatchString(v.ID) && !v.LeaseUntil.IsZero() && !v.Deadline.IsZero() && !v.LeaseUntil.After(v.Deadline)
}
func (c *Remote) Reserve(ctx context.Context,r ReserveRequest)(v Reservation,err error) {
	err = c.call(ctx,"reserve",r,&v)
	if err == nil && (!reservationValid(v) || (!v.Replayed && (v.State != "held" || !uuid.MatchString(v.LeaseToken))) ||
		(v.Replayed && v.LeaseToken != "")) { return Reservation{},ErrUnavailable }
	return
}
func (c *Remote) Dispatch(ctx context.Context,r Claim,seconds int)(v Reservation,err error) {
	err = c.call(ctx,"dispatch",dispatchRequest{r,seconds},&v)
	if err == nil && (!reservationValid(v) || v.Replayed || v.State != "dispatching" || v.LeaseToken != "") {
		return Reservation{},ErrUnavailable
	}
	return
}
func (c *Remote) Release(ctx context.Context,r Claim)error {
	var a ack
	err := c.call(ctx,"release",r,&a)
	if err == nil && !a.OK { return ErrUnavailable }
	return err
}
func (c *Remote) Finish(ctx context.Context,r Receipt)error {
	var a ack
	err := c.call(ctx,"finish",r,&a)
	if err == nil && !a.OK { return ErrUnavailable }
	return err
}
func (c *Remote) ReadUsage(ctx context.Context,s Scope)(u Usage,err error) {
	err = c.call(ctx,"usage",s,&u)
	if err == nil && (u.Scope != s || u.CostBasis != "N/A" || u.SubscriptionUSDPerCall != nil || !u.Limits.valid()) {
		return Usage{},ErrUnavailable
	}
	return
}
