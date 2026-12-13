package providers

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"
)

var jobIDPattern = regexp.MustCompile(`^job_[0-9a-f]{32}$`)

// Client is the trusted Broker-side contract. It never exposes the service token
// to worker code, follows redirects, uses a proxy, or retries dispatch.
type Client struct {
	base string
	token string
	http *http.Client
}

func NewClient(base, token string) (*Client,error) {
	u,err:=url.Parse(base)
	if err!=nil || (u.Scheme!="http" && u.Scheme!="https") || u.Host=="" ||
		u.User!=nil || (u.Path!="" && u.Path!="/") || u.RawQuery!="" || u.Fragment!="" || !bearer.MatchString(token) {
		return nil,errors.New("invalid gateway client configuration")
	}
	return &Client{base:strings.TrimSuffix(base,"/"),token:token,http:&http.Client{
		Timeout:15*time.Second,
		Transport:&http.Transport{IdleConnTimeout:30*time.Second,MaxIdleConnsPerHost:2},
		CheckRedirect:func(*http.Request,[]*http.Request)error{return http.ErrUseLastResponse},
	}},nil
}

func (c *Client) call(ctx context.Context, method,path string, body []byte, statuses ...int) (Job,error) {
	var job Job
	r,err:=http.NewRequestWithContext(ctx,method,c.base+path,bytes.NewReader(body))
	if err!=nil{return job,errors.New("invalid gateway request")}
	r.Header.Set("Authorization","Bearer "+c.token)
	if body!=nil {r.Header.Set("Content-Type","application/json")}
	resp,err:=c.http.Do(r)
	if err!=nil{return job,&Problem{503,"gateway_unavailable"}}
	defer resp.Body.Close()
	// JSON string escaping may expand the 256 KB output to six times its size.
	raw,err:=io.ReadAll(io.LimitReader(resp.Body,2*1024*1024+1))
	if err!=nil || len(raw)>2*1024*1024 || !strictJSON(raw) {return job,&Problem{502,"invalid_gateway_response"}}
	accepted:=false
	for _,status:=range statuses{if status==resp.StatusCode{accepted=true}}
	if !accepted {
		var envelope struct{Error *Problem `json:"error"`}
		if json.Unmarshal(raw,&envelope)==nil && envelope.Error!=nil &&
			envelope.Error.HTTP==resp.StatusCode && identifier.MatchString(envelope.Error.Code) {
			return job,envelope.Error
		}
		return job,&Problem{502,"invalid_gateway_response"}
	}
	d:=json.NewDecoder(bytes.NewReader(raw))
	d.DisallowUnknownFields()
	if d.Decode(&job)!=nil || !validJob(job) {return Job{},&Problem{502,"invalid_gateway_response"}}
	return job,nil
}

func validJob(j Job) bool {
	if !jobIDPattern.MatchString(j.ID) || !identifier.MatchString(j.RequestID) ||
		!identifier.MatchString(j.RunID) || !identifier.MatchString(j.Model) ||
		j.Provider!="codex" || j.DurationMS<0 {return false}
	switch j.Status {
	case "running","cancelling":
		return j.Output==nil && j.Error==nil
	case "completed":
		if j.Output==nil || j.Error!=nil || strings.TrimSpace(j.Output.OutputText)=="" || len(j.Output.OutputText)>outputLimit{return false}
		u:=j.Output.Usage
		return u==nil || (validTokenCount(u.InputTokens) && validTokenCount(u.OutputTokens) && validTokenCount(u.CachedInputTokens))
	case "failed","cancelled","timed_out":
		return j.Output==nil && j.Error!=nil && j.Error.HTTP>=400 && j.Error.HTTP<=599 && identifier.MatchString(j.Error.Code)
	default:return false
	}
}

func (c *Client) Submit(ctx context.Context, req Request) (Job,error) {
	body,err:=json.Marshal(req)
	if err!=nil{return Job{},errors.New("invalid gateway request")}
	j,err:=c.call(ctx,http.MethodPost,"/v1/jobs",body,200,202)
	if err==nil && (j.RequestID!=req.RequestID || j.RunID!=req.RunID || j.Model!=req.Model || j.Provider!=req.Provider) {
		return Job{},&Problem{502,"gateway_binding_mismatch"}
	}
	return j,err
}

func (c *Client) Get(ctx context.Context,id string) (Job,error) {return c.byID(ctx,http.MethodGet,id,"")}
func (c *Client) Cancel(ctx context.Context,id string) (Job,error) {return c.byID(ctx,http.MethodPost,id,"/cancel")}
func (c *Client) byID(ctx context.Context,method,id,suffix string)(Job,error){
	if !jobIDPattern.MatchString(id){return Job{},errors.New("invalid job id")}
	j,err:=c.call(ctx,method,"/v1/jobs/"+id+suffix,nil,200)
	if err==nil && j.ID!=id{return Job{},&Problem{502,"gateway_binding_mismatch"}}
	return j,err
}

// EvaluatorJSON gates structured judge output. It is not a grader and never
// invents a score: a caller must classify an error as INVALID, not zero/pass.
func EvaluatorJSON(j Job, expectedSchema []byte) (json.RawMessage,error) {
	invalid:=errors.New("invalid_evaluator_response")
	if !validJob(j) || j.Status!="completed" || j.Output==nil || len(j.Output.OutputJSON)==0{return nil,invalid}
	s,_,ok:=parseSchema(expectedSchema)
	if !ok || !validateOutput(s,j.Output.OutputText) || !validateOutput(s,string(j.Output.OutputJSON)){return nil,invalid}
	var a,b bytes.Buffer
	if json.Compact(&a,[]byte(j.Output.OutputText))!=nil || json.Compact(&b,j.Output.OutputJSON)!=nil || !bytes.Equal(a.Bytes(),b.Bytes()){return nil,invalid}
	return append(json.RawMessage(nil),b.Bytes()...),nil
}

func validTokenCount(n *int64) bool { return n == nil || *n >= 0 }
