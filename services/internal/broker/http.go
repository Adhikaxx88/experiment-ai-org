package broker

import (
	"database/sql"
	"encoding/json"
	"errors"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/knowledge"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/sandboxrunner"
	"io"
	"mime"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/evidence"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/identity"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/policy"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/providers"
	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/registry"
)

func Open(db *sql.DB, gateway, token string) (*Service, error) {
	if db == nil {
		return nil, errors.New("missing database")
	}
	f, err := os.Open(os.Getenv("NUSA_BROKER_POLICY_FILE"))
	if err != nil {
		return nil, err
	}
	defer f.Close()
	raw, err := io.ReadAll(io.LimitReader(f, 65537))
	if err != nil || len(raw) > 65536 {
		return nil, errors.New("invalid policy file")
	}
	engine, err := policy.Load(raw)
	if err != nil {
		return nil, err
	}
	catalog, err := registry.NewCatalog(os.Getenv("NUSA_CODEX_MODELS"))
	if err != nil {
		return nil, err
	}
	var client *providers.Client
	if token != "" {
		client, err = providers.NewClient(gateway, token)
		if err != nil {
			return nil, err
		}
	}
	ev, err := evidence.Open(db)
	if err != nil {
		return nil, err
	}
	runner := sandboxrunner.Runner{Repository: os.Getenv("NUSA_SANDBOX_REPOSITORY"), Revision: os.Getenv("NUSA_SANDBOX_REVISION"), WorkspaceRoot: os.Getenv("NUSA_SANDBOX_WORKSPACE"), GuestFile: os.Getenv("NUSA_SANDBOX_GUEST")}
	ks := knowledge.Store{DB: db}
	if config := os.Getenv("NUSA_KB_OPENROUTER_CONFIG"); config != "" {
		ks.Remote, err = knowledge.NewOpenRouter(config)
		if err != nil {
			ev.Close()
			return nil, err
		}
	}
	if file := os.Getenv("NUSA_KB_MODEL"); file != "" {
		ks.Model, err = knowledge.Load(file, os.Getenv("NUSA_KB_MODEL_SHA256"))
		if err != nil {
			ev.Close()
			return nil, err
		}
	}
	service := &Service{KB: ks, Sandbox: runner, DB: db, IAM: identity.Service{DB: db, Catalog: catalog, Policy: engine}, Evidence: ev, Gateway: client}
	if err := service.openOffline(); err != nil {
		ev.Close()
		return nil, err
	}
	return service, nil
}

func single(h http.Header, key string) string {
	v := h.Values(key)
	if len(v) != 1 {
		return ""
	}
	return v[0]
}

func (s *Service) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Type", "application/json")
	if r.URL.Path == "/internal/v1/offline/step" && s.offline != nil {
		s.offlineStep(w, r)
		return
	}
	if (r.URL.Path == "/internal/v1/heartbeat" || r.URL.Path == "/internal/v1/cancel-task") && r.URL.RawQuery == "" {
		s.controlSignal(w, r)
		return
	}
	if r.URL.Path != "/internal/v1/actions" || r.URL.RawQuery != "" {
		http.NotFound(w, r)
		return
	}
	if r.Method != "POST" {
		w.Header().Set("Allow", "POST")
		w.WriteHeader(405)
		return
	}
	auth := single(r.Header, "Authorization")
	if !strings.HasPrefix(auth, "Bearer ") || len(auth) <= 7 {
		w.WriteHeader(401)
		return
	}
	media, _, err := mime.ParseMediaType(single(r.Header, "Content-Type"))
	if err != nil || media != "application/json" {
		w.WriteHeader(415)
		return
	}
	grant := single(r.Header, "Nusa-Grant")
	g, _ := json.Marshal(grant)
	if c.Validate("UUID", g) != nil {
		w.WriteHeader(400)
		return
	}
	var versions registry.Versions
	for h, target := range map[string]*int64{"Nusa-Agent-Version": &versions.Agent, "Nusa-Tool-Version": &versions.Tool, "Nusa-Model-Version": &versions.Model, "Nusa-Resource-Version": &versions.Resource} {
		n := single(r.Header, h)
		v, err := strconv.ParseInt(n, 10, 64)
		if err != nil || v < 1 || strconv.FormatInt(v, 10) != n {
			w.WriteHeader(400)
			return
		}
		*target = v
	}
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 65536))
	if err != nil {
		w.WriteHeader(413)
		return
	}
	_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(75 * time.Second))
	res, err := s.Execute(r.Context(), identity.SecretFromTransport(auth[7:]), c.UUID(grant), versions, body)
	if err != nil {
		w.WriteHeader(httpStatus(err))
		if res.Action != "" {
			_ = json.NewEncoder(w).Encode(res)
		}
		return
	}
	switch res.State {
	case "WAITING_APPROVAL":
		w.WriteHeader(202)
	case "QUOTA_EXHAUSTED":
		w.WriteHeader(429)
	case "DENY":
		w.WriteHeader(403)
	case "NEEDS_REVIEW":
		w.WriteHeader(409)
	}
	_ = json.NewEncoder(w).Encode(res)
}
