// Package api is the sole live HTTP surface. Identity comes from a local
// capability, never from request fields, forwarded headers or URL parameters.
package api

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net"
	"net/http"
	"os"
	"regexp"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/store"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/telemetry"
	"github.com/lib/pq"
)

type object = map[string]any
type grant struct {
	Project c.UUID `json:"project"`
	Actor   c.Key  `json:"actor"`
	Role    string `json:"role"`
	Digest  string `json:"sha256"`
}
type session struct {
	grant
	until time.Time
}
type server struct {
	store.Store
	audit    *evidence.Store
	ready    func(context.Context) bool
	mux      *http.ServeMux
	grants   map[string]grant
	mu       sync.Mutex
	sessions map[string]session
	minute   int64
	counts   map[string]int
	drafts   sync.Mutex
}
type request struct {
	*http.Request
	session
	token string
	raw   []byte
	flush func() error
}
type endpoint func(http.ResponseWriter, *request) error

var (
	invalid      = c.ErrInvalid
	denied       = store.ErrScope
	conflict     = store.ErrConflict
	unauthorized = errors.New("unauthorized")
	limited      = errors.New("rate limit")
	hex64        = regexp.MustCompile("^[a-f0-9]{64}$")
)

func valid(kind string, v any) bool {
	b, _ := json.Marshal(v)
	return c.Validate(kind, b) == nil
}

func New(db *sql.DB, audit *evidence.Store, ready func(context.Context) bool) (http.Handler, error) {
	s := &server{Store: store.Store{DB: db}, audit: audit, ready: ready, mux: http.NewServeMux(), grants: map[string]grant{}, sessions: map[string]session{}}
	if config := os.Getenv("NUSA_API_GRANTS"); config != "" {
		var list []grant
		if json.Unmarshal([]byte(config), &list) != nil {
			return nil, invalid
		}
		for _, g := range list {
			if !valid("UUID", g.Project) || !valid("Key", g.Actor) || !hex64.MatchString(g.Digest) || s.grants[g.Digest].Actor != "" {
				return nil, invalid
			}
			switch g.Role {
			case "admin", "owner", "approver", "worker", "auditor":
			default:
				return nil, invalid
			}
			s.grants[g.Digest] = g
		}
	}
	s.routes()
	// T03's recorder intentionally exposes only ResponseWriter. Retain the
	// original transport flush operation without bypassing its status logging.
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		telemetry.HTTP(http.HandlerFunc(func(out http.ResponseWriter, r *http.Request) {
			out.Header().Set("Cache-Control", "no-store")
			out.Header().Set("X-Content-Type-Options", "nosniff")
			s.mux.ServeHTTP(&streamWriter{out, http.NewResponseController(w).Flush}, r)
		})).ServeHTTP(w, r)
	}), nil
}

type streamWriter struct {
	http.ResponseWriter
	flush func() error
}

func reply(w http.ResponseWriter, n int, data any) error {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(n)
	_ = json.NewEncoder(w).Encode(data)
	return nil
}

func fail(w http.ResponseWriter, r *http.Request, err error) {
	n := 503
	var pg *pq.Error
	switch {
	case errors.Is(err, invalid):
		n = 400
	case errors.Is(err, unauthorized):
		n = 401
	case errors.Is(err, denied), errors.Is(err, evidence.ErrScope), errors.Is(err, sql.ErrNoRows):
		n = 403
	case errors.Is(err, conflict), errors.As(err, &pg) && pg.Code.Class() == "23":
		n = 409
	case errors.Is(err, limited):
		n = 429
		w.Header().Set("Retry-After", "60")
	}
	code := map[int]string{400: "INVALID", 401: "UNAUTHENTICATED", 403: "FORBIDDEN", 409: "CONFLICT", 429: "RATE_LIMIT", 503: "UNAVAILABLE"}[n]
	reply(w, n, object{"error": object{"code": code, "trace_id": telemetry.ID(r.Context())}})
}

func (s *server) allow(k string, max int) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if now := time.Now().Unix() / 60; now != s.minute {
		s.minute = now
		s.counts = map[string]int{}
	}
	if len(s.counts) >= 8192 && s.counts[k] == 0 {
		return false
	}
	s.counts[k]++
	return s.counts[k] <= max
}

func digest(token string) string {
	sum := sha256.Sum256([]byte(token))
	return hex.EncodeToString(sum[:])
}

func (s *server) authenticate(r *request, login bool) error {
	host, _, _ := net.SplitHostPort(r.RemoteAddr)
	limit := 600
	prefix := "http/"
	if login {
		limit = 20
		prefix = "login/"
	}
	if !s.allow(prefix+host, limit) {
		return limited
	}
	h := r.Header.Values("Authorization")
	if len(h) != 1 || !strings.HasPrefix(h[0], "Bearer ") || !hex64.MatchString(h[0][7:]) {
		return unauthorized
	}
	r.token = digest(h[0][7:])
	if login {
		g, ok := s.grants[r.token]
		if !ok {
			return unauthorized
		}
		r.grant = g
		return nil
	}
	if !s.active(r) {
		return unauthorized
	}
	if !s.allow("actor/"+string(r.Project)+"/"+string(r.Actor), 120) {
		return limited
	}
	return nil
}

func (s *server) active(r *request) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	r.session = s.sessions[r.token]
	return time.Now().Before(r.until)
}

func (s *server) login(w http.ResponseWriter, r *request) error {
	b := make([]byte, 32)
	rand.Read(b)
	token := hex.EncodeToString(b)
	s.mu.Lock()
	now := time.Now()
	for k, v := range s.sessions {
		if !now.Before(v.until) {
			delete(s.sessions, k)
		}
	}
	if len(s.sessions) >= 4096 {
		s.mu.Unlock()
		return limited
	}
	until := now.Add(30 * time.Minute)
	s.sessions[digest(token)] = session{r.grant, until}
	s.mu.Unlock()
	return reply(w, 201, object{"token": token, "expires_at": until, "actor": r.Actor, "project": r.Project, "role": r.Role})
}

func (s *server) logout(w http.ResponseWriter, r *request) error {
	s.mu.Lock()
	delete(s.sessions, r.token)
	s.mu.Unlock()
	w.WriteHeader(204)
	return nil
}

func (s *server) route(pattern, roles string, body bool, fn endpoint) {
	s.mux.HandleFunc(pattern, func(w http.ResponseWriter, in *http.Request) {
		r := &request{Request: in, flush: w.(*streamWriter).flush}
		if err := s.authenticate(r, pattern == "POST /api/v1/session"); err != nil {
			fail(w, in, err)
			return
		}
		if roles != "" && !strings.Contains(" "+roles+" ", " "+r.Role+" ") {
			fail(w, in, denied)
			return
		}
		for _, key := range []string{"id", "action", "artifact", "doc"} {
			if v := r.PathValue(key); v != "" && !valid("UUID", v) {
				fail(w, in, invalid)
				return
			}
		}
		raw, err := io.ReadAll(http.MaxBytesReader(w, in.Body, 256<<10))
		if err != nil || in.URL.RawQuery != "" || body != (len(raw) > 0) || in.Method == "HEAD" {
			fail(w, in, invalid)
			return
		}
		if body {
			typ, _, err := mime.ParseMediaType(in.Header.Get("Content-Type"))
			if err != nil || typ != "application/json" || len(in.Header.Values("Content-Type")) != 1 || !json.Valid(raw) || !utf8.Valid(raw) {
				fail(w, in, invalid)
				return
			}
			r.raw = raw
		}
		ctx, cancel := context.WithTimeout(r.Context(), 20*time.Second)
		defer cancel()
		r.Request = in.WithContext(ctx)
		if err := fn(w, r); err != nil {
			fail(w, in, err)
		}
	})
}

// All non-Case inputs are closed single-string objects. Count tokens to
// reject duplicates, case aliases, null and unexpected keys.
func (r *request) field(key, kind string) (string, error) {
	d := json.NewDecoder(strings.NewReader(string(r.raw)))
	start, _ := d.Token()
	name, _ := d.Token()
	v, _ := d.Token()
	value, ok := v.(string)
	if start != json.Delim('{') || name != key || !ok || d.More() || strings.ContainsRune(value, 0) || !valid(kind, value) {
		return "", invalid
	}
	return value, nil
}

func (s *server) routes() {
	s.mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) { reply(w, 200, object{"status": "ok"}) })
	s.mux.HandleFunc("GET /ready", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
		defer cancel()
		if !s.ready(ctx) {
			reply(w, 503, object{"detail": "Service not ready"})
			return
		}
		reply(w, 200, object{"status": "ok"})
	})
	s.route("GET /api/v1/governance", "owner", false, s.governanceState)
	s.route("GET /api/v1/governance/proposals/{doc}", "owner", false, s.governanceProposal)
	s.route("POST /api/v1/governance/{doc}/{mode}", "owner", true, s.governanceChange)
	s.route("POST /api/v1/session", "", false, s.login)
	s.route("DELETE /api/v1/session", "", false, s.logout)
	s.route("POST /api/v1/runs", "owner", true, s.create)
	s.route("GET /api/v1/runs", "owner auditor", false, s.recent)
	s.route("GET /api/v1/runs/{id}/tasks", "owner auditor", false, s.tasks)
	s.route("GET /api/v1/cases/{case}", "owner", false, s.getCase)
	s.route("GET /api/v1/runs/{id}", "owner auditor", false, s.get)
	s.route("GET /api/v1/runs/{id}/events", "owner auditor", false, s.events)
	s.route("GET /api/v1/runs/{id}/artifacts/{artifact}", "owner auditor", false, s.artifact)
	s.route("GET /api/v1/benchmarks/{id}", "owner auditor", false, s.get)
	s.route("POST /api/v1/runs/{id}/cancel", "owner", false, s.cancel)
	s.route("POST /api/v1/claims", "worker", false, s.claim)
	s.route("GET /api/v1/runs/{id}/offline-activation", "worker", false, s.offlineActivation)
	s.route("GET /api/v1/runs/{id}/tasks/{task}/receipt-status", "worker", false, s.receiptStatus)
	s.route("POST /api/v1/runs/{id}/heartbeat", "worker", false, s.heartbeat)
	s.route("POST /api/v1/runs/{id}/release-completion/{action}", "worker", false, s.completeReleasedTask)
	s.route("GET /api/v1/runs/{id}/product-batch", "approver", false, s.productBatch)
	s.route("POST /api/v1/runs/{id}/product-batch", "approver", true, s.productBatch)
	s.route("GET /api/v1/approvals", "approver", false, s.pending)
	s.route("GET /api/v1/runs/{id}/approvals/{action}", "approver", false, s.approval)
	s.route("POST /api/v1/runs/{id}/approvals/{action}", "approver", true, s.approval)
	for _, method := range []string{"GET", "POST", "PUT", "DELETE"} {
		write := method == "POST" || method == "PUT"
		roles := "admin"
		if method == "GET" {
			roles = "admin owner"
		}
		s.route(method+" /api/v1/project", roles, write, s.project)
		for _, kind := range []string{"kb", "policies"} {
			s.route(method+" /api/v1/"+kind+"/{doc}", roles, write, s.draft)
		}
	}
}
