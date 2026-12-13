// Package providers implements the Codex-only gateway job state machine.
package providers

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"regexp"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/quota"
)

const bodyLimit = 65536
const outputLimit = 256000
const jobLimit = 1024

var identifier = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`)
var bearer = regexp.MustCompile(`^[!-~]{32,256}$`)

type Request struct {
	RequestID      string          `json:"request_id"`
	RunID          string          `json:"run_id"`
	ProjectID string `json:"project_id,omitempty"`
	AgentID string `json:"agent_id,omitempty"`
	Purpose string `json:"purpose,omitempty"`
	Provider       string          `json:"provider"`
	Model          string          `json:"model"`
	Prompt         string          `json:"prompt"`
	Schema         json.RawMessage `json:"schema,omitempty"`
	TimeoutSeconds int             `json:"timeout_seconds,omitempty"`
	MaxOutputBytes int             `json:"max_output_bytes,omitempty"`
}
type Result struct {
	OutputText string          `json:"output_text"`
	OutputJSON json.RawMessage `json:"output_json,omitempty"`
	Usage      *Usage          `json:"usage"`
}
type Usage struct {
	InputTokens       *int64 `json:"input_tokens"`
	OutputTokens      *int64 `json:"output_tokens"`
	CachedInputTokens *int64 `json:"cached_input_tokens"`
}
type Problem struct {
	HTTP int    `json:"http_status"`
	Code string `json:"code"`
}

func (p *Problem) Error() string { return p.Code }

// Adapter must not return until its execution and child cleanup are complete.
type Adapter interface {
	Execute(context.Context, string, Request) (Result, *Problem)
}
type Job struct {
	ID         string   `json:"job_id"`
	RequestID  string   `json:"request_id"`
	RunID      string   `json:"run_id"`
	Provider   string   `json:"provider"`
	Model      string   `json:"model"`
	Status     string   `json:"status"`
	Output     *Result  `json:"result,omitempty"`
	Error      *Problem `json:"error,omitempty"`
	DurationMS int64    `json:"duration_ms"`
}
type entry struct {
	job     Job
	hash    [32]byte
	cancel  context.CancelFunc
	started time.Time
	quotaClaim *quota.Claim
	recoveredReceipt *quota.Receipt
}
type Server struct {
	mu       sync.Mutex
	jobs     map[string]*entry
	requests map[string]*entry
	models   map[string]string
	auth     [32]byte
	adapter  Adapter
	busy     bool
	enabled  bool
	closed   bool
	journal  *journal
	quota quota.Gate
}

// NewServer accepts only an explicitly configured registry. Empty token leaves the
// process probeable but disables every protected route; no default credential.
func NewServer(token string, models map[string]string, adapter Adapter) (*Server, error) {
	if token != "" && !bearer.MatchString(token) {
		return nil, errors.New("invalid gateway token")
	}
	m := make(map[string]string, len(models))
	for alias, model := range models {
		if !identifier.MatchString(alias) || !identifier.MatchString(model) {
			return nil, errors.New("invalid model registry")
		}
		m[alias] = model
	}
	return &Server{jobs: make(map[string]*entry), requests: make(map[string]*entry), models: m, auth: sha256.Sum256([]byte("Bearer " + token)), adapter: adapter, enabled: token != "" && len(m) > 0 && adapter != nil}, nil
}
func reply(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(payload)
}
func fail(w http.ResponseWriter, status int, code string) {
	reply(w, status, map[string]any{"error": &Problem{status, code}})
}
func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method == "GET" && r.URL.Path == "/health" {
		reply(w, 200, map[string]string{"status": "ok"})
		return
	}
	if r.Method == "GET" && r.URL.Path == "/ready" {
		s.mu.Lock()
		closed := s.closed
		s.mu.Unlock()
		if closed {
			fail(w, 503, "gateway_stopping")
			return
		}
		mode := "disabled"
		if s.enabled {
			mode = "configured"
		}
		// Infrastructure readiness is not a live login or inference guarantee.
		reply(w, 200, map[string]string{"status": "ok", "execution": mode})
		return
	}
	if r.URL.RawQuery != "" && !(r.Method == "GET" && r.URL.Path == "/v1/usage") {
		fail(w, 400, "invalid_query")
		return
	}
	if !s.enabled {
		fail(w, 503, "gateway_not_configured")
		return
	}
	auth := sha256.Sum256([]byte(r.Header.Get("Authorization")))
	if len(r.Header.Values("Authorization")) != 1 || subtle.ConstantTimeCompare(auth[:], s.auth[:]) != 1 {
		fail(w, 401, "unauthorized")
		return
	}
	switch {
	case r.Method == "GET" && r.URL.Path == "/v1/usage":
		s.usage(w,r)
	case r.Method == "GET" && r.URL.Path == "/v1/providers":
		reply(w, 200, map[string]any{"providers": []string{"codex"}})
	case r.Method == "GET" && r.URL.Path == "/v1/models":
		reply(w, 200, map[string]any{"provider": "codex", "models": s.models})
	case r.Method == "POST" && r.URL.Path == "/v1/jobs":
		s.submit(w, r)
	case strings.HasPrefix(r.URL.Path, "/v1/jobs/"):
		id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
		if r.Method == "GET" && !strings.Contains(id, "/") {
			s.get(w, id)
			return
		}
		if r.Method == "POST" && strings.HasSuffix(id, "/cancel") {
			s.cancelJob(w, strings.TrimSuffix(id, "/cancel"))
			return
		}
		fail(w, 404, "not_found")
	default:
		fail(w, 404, "not_found")
	}
}

// strictJSON rejects duplicate keys and excessive nesting, then decodes exactly one value.
func strictJSON(data []byte) bool {
	if !utf8.Valid(data) {
		return false
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.UseNumber()
	var walk func(int) bool
	walk = func(depth int) bool {
		if depth > 64 {
			return false
		}
		t, e := d.Token()
		if e != nil {
			return false
		}
		switch t {
		case json.Delim('{'):
			seen := map[string]bool{}
			for d.More() {
				k, e := d.Token()
				key, ok := k.(string)
				if e != nil || !ok || seen[key] {
					return false
				}
				seen[key] = true
				if !walk(depth + 1) {
					return false
				}
			}
			end, e := d.Token()
			return e == nil && end == json.Delim('}')
		case json.Delim('['):
			for d.More() {
				if !walk(depth + 1) {
					return false
				}
			}
			end, e := d.Token()
			return e == nil && end == json.Delim(']')
		case json.Delim('}'), json.Delim(']'):
			return false
		default:
			return true
		}
	}
	if !walk(0) {
		return false
	}
	_, e := d.Token()
	return e == io.EOF
}
func (s *Server) submit(w http.ResponseWriter, r *http.Request) {
	media, _, e := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if e != nil || media != "application/json" {
		fail(w, 415, "json_required")
		return
	}
	data, e := io.ReadAll(http.MaxBytesReader(w, r.Body, bodyLimit))
	if e != nil {
		fail(w, 413, "body_size")
		return
	}
	var req Request
	var keys map[string]json.RawMessage
	if json.Unmarshal(data, &keys) != nil {
		fail(w, 400, "invalid_json")
		return
	}
	for k, raw := range keys {
		if bytes.Equal(bytes.TrimSpace(raw), []byte("null")) {
			fail(w, 400, "invalid_request")
			return
		}
		switch k {
		case "request_id", "run_id", "provider", "model", "prompt", "schema", "timeout_seconds", "max_output_bytes", "project_id", "agent_id", "purpose":
		default:
			fail(w, 400, "invalid_request")
			return
		}
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if !strictJSON(data) || d.Decode(&req) != nil {
		fail(w, 400, "invalid_json")
		return
	}
	model, ok := s.models[req.Model]
	if !identifier.MatchString(req.RequestID) || !identifier.MatchString(req.RunID) || req.Provider != "codex" || !ok || strings.TrimSpace(req.Prompt) == "" {
		fail(w, 400, "invalid_request")
		return
	}
	if req.Purpose != "" && req.Purpose != "model" && req.Purpose != "judge" {
		fail(w,400,"invalid_request");return
	}
	if req.TimeoutSeconds == 0 {
		req.TimeoutSeconds = 180
	}
	if req.MaxOutputBytes == 0 {
		req.MaxOutputBytes = outputLimit
	}
	if req.TimeoutSeconds < 1 || req.TimeoutSeconds > 900 || req.MaxOutputBytes < 1 || req.MaxOutputBytes > outputLimit {
		fail(w, 400, "invalid_limits")
		return
	}
	var expected *schema
	if len(req.Schema) != 0 {
		var ok bool
		expected, req.Schema, ok = parseSchema(req.Schema)
		if !ok {
			fail(w, 400, "schema_not_supported")
			return
		}
	}
	normalized, _ := json.Marshal(req)
	digest := sha256.Sum256(normalized)
	s.mu.Lock()
	if old, exists := s.requests[req.RequestID]; exists {
		j := old.job
		match := old.hash == digest
		s.mu.Unlock()
		if !match {
			fail(w, 409, "idempotency_conflict")
			return
		}
		reply(w, 200, j)
		return
	}
	if s.closed {
		s.mu.Unlock()
		fail(w, 503, "gateway_stopping")
		return
	}
	if s.busy {
		s.mu.Unlock()
		w.Header().Set("Retry-After", "1")
		fail(w, 429, "gateway_busy")
		return
	}
	if len(s.jobs) >= jobLimit {
		s.mu.Unlock()
		fail(w, 503, "job_capacity")
		return
	}
	var b [16]byte
	if _, e := rand.Read(b[:]); e != nil {
		s.mu.Unlock()
		fail(w, 503, "id_unavailable")
		return
	}
	claim,quotaDeadline,problem:=s.reserveQuota(r.Context(),req,digest)
	if problem!=nil {s.mu.Unlock();fail(w,problem.HTTP,problem.Code);return}
	deadline:=time.Now().Add(time.Duration(req.TimeoutSeconds)*time.Second)
	if !quotaDeadline.IsZero()&&quotaDeadline.Before(deadline){deadline=quotaDeadline}
	if !deadline.After(time.Now()){
		s.releaseQuota(claim);s.mu.Unlock();fail(w,409,"quota_deadline");return
	}
	ctx,cancel:=context.WithDeadline(context.Background(),deadline)
	en := &entry{job: Job{ID: "job_" + hex.EncodeToString(b[:]), RequestID: req.RequestID, RunID: req.RunID, Provider: "codex", Model: req.Model, Status: "running"}, hash: digest, cancel: cancel, started: time.Now(), quotaClaim:claim}
	// Reserve the request durably before starting a CLI process. An uncertain
	// write disables further dispatch rather than risking replay after restart.
	if s.journal != nil {
		if err := s.journal.reserve(en); err != nil {
			s.closed = true
			s.releaseQuota(claim)
			s.mu.Unlock()
			cancel()
			fail(w, 503, "job_journal_unavailable")
			return
		}
	}
	s.jobs[en.job.ID] = en
	s.requests[req.RequestID] = en
	s.busy = true
	j := en.job
	s.mu.Unlock()
	go s.execute(ctx, en, model, req, expected)
	reply(w, 202, j)
}
func (s *Server) execute(ctx context.Context, en *entry, model string, req Request, expected *schema) {
	var result Result
	problem:=s.dispatchQuota(ctx,en.quotaClaim,req.TimeoutSeconds)
	dispatched:=problem==nil
	if dispatched { result,problem=s.adapter.Execute(ctx,model,req) }
	result.OutputJSON=nil
	if problem==nil&&expected!=nil{
		if validateOutput(expected,result.OutputText){result.OutputJSON=json.RawMessage(result.OutputText)}else{problem=&Problem{502,"invalid_structured_output"}}
	}
	s.mu.Lock()
	j:=en.job
	j.DurationMS=time.Since(en.started).Milliseconds()
	switch {
	case j.Status=="cancelling"||errors.Is(ctx.Err(),context.Canceled):
		j.Status="cancelled";j.Error=&Problem{409,"cancelled"}
	case errors.Is(ctx.Err(),context.DeadlineExceeded):
		j.Status="timed_out";j.Error=&Problem{504,"codex_timeout"}
	case problem!=nil:
		j.Status="failed";j.Error=problem
	case !utf8.ValidString(result.OutputText)||strings.TrimSpace(result.OutputText)==""||len(result.OutputText)>req.MaxOutputBytes:
		j.Status="failed";j.Error=&Problem{502,"invalid_codex_output"}
	default:
		j.Status="completed";j.Output=&result
	}
	// Hold the active slot until durable accounting completes. Do not publish
	// terminal success or permit subsequent admission on an uncertain settle.
	if dispatched {
		if p:=s.finishQuota(en.quotaClaim,j,result);p!=nil{
			j.Status="failed";j.Output=nil;j.Error=p;s.closed=true
		}
	}
	en.job=j
	en.cancel()
	s.busy=false
	s.mu.Unlock()
}
func (s *Server) get(w http.ResponseWriter, id string) {
	s.mu.Lock()
	en, ok := s.jobs[id]
	var j Job
	if ok {
		j = en.job
	}
	s.mu.Unlock()
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	reply(w, 200, j)
}
func (s *Server) cancelJob(w http.ResponseWriter, id string) {
	s.mu.Lock()
	en, ok := s.jobs[id]
	var j Job
	if ok {
		if en.job.Status == "running" {
			en.job.Status = "cancelling"
			en.cancel()
		}
		j = en.job
	}
	s.mu.Unlock()
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	reply(w, 200, j)
}

// Close rejects new jobs and cancels active execution; callers must wait for Idle.
func (s *Server) Close() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.closed = true
	for _, en := range s.jobs {
		if en.job.Status == "running" {
			en.job.Status = "cancelling"
			en.cancel()
		}
	}
}
func (s *Server) Idle() bool { s.mu.Lock(); defer s.mu.Unlock(); return !s.busy }
