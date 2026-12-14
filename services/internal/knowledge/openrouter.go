package knowledge

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	c "github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/contracts"
	"io"
	"math"
	"net"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"
)

const embeddingModel = "openai/text-embedding-3-small"
const embeddingEndpoint = "https://openrouter.ai/api/v1/embeddings"

type OpenRouter struct {
	Tenant       c.UUID `json:"tenant"`
	Project      c.UUID `json:"project"`
	Resource     c.Key  `json:"resource"`
	socketClient *http.Client
	secretFile   string
	client       *http.Client
	mu           sync.Mutex
	window       int64
	used         int
}

func NewOpenRouter(raw string) (*OpenRouter, error) {
	var p OpenRouter
	dec := json.NewDecoder(strings.NewReader(raw))
	dec.DisallowUnknownFields()

	if dec.Decode(&p) != nil || dec.Decode(new(any)) != io.EOF {
		return nil, errors.New("invalid embedding scope")
	}
	key, _ := json.Marshal(p.Resource)
	if !validID(p.Tenant) || !validID(p.Project) || c.Validate("Key", key) != nil {
		return nil, errors.New("invalid embedding scope")
	}
	p.client = &http.Client{Timeout: 8 * time.Second, Transport: &http.Transport{MaxConnsPerHost: 1}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}

	return &p, nil
}
func (p *OpenRouter) matches(t, project c.UUID, r c.Key) bool {
	return t == p.Tenant && project == p.Project && r == p.Resource
}
func (p *OpenRouter) fingerprint() string {
	return fmt.Sprintf("%x", sha256.Sum256([]byte("openrouter:openai:"+embeddingModel+":50:float:v1")))
}

const SocketPath = "/kb-socket/embedding.sock"

func (p *OpenRouter) embed(ctx context.Context, text string) (string, error) {
	cli := p.socketClient
	if cli == nil {
		tr := &http.Transport{DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			var d net.Dialer
			return d.DialContext(ctx, "unix", SocketPath)
		}}
		defer tr.CloseIdleConnections()
		cli = &http.Client{Timeout: 10 * time.Second, Transport: tr, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	}
	req, err := http.NewRequestWithContext(ctx, "POST", "http://kb/embedding", strings.NewReader(text))
	if err != nil {
		return "", err
	}
	resp, err := cli.Do(req)
	if err != nil {
		return "", errors.New("private embedding adapter unavailable")
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return "", errors.New("embedding request failed")
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 4097))
	if err != nil || len(raw) > 4096 {
		return "", errors.New("invalid private embedding response")
	}
	var vals []float64
	if json.Unmarshal(raw, &vals) != nil || len(vals) != Width {
		return "", errors.New("invalid private embedding dimensions")
	}
	return string(raw), nil
}
func EmbeddingHandler() http.Handler {
	p := &OpenRouter{secretFile: "/run/secrets/kb_openrouter", client: &http.Client{Timeout: 8 * time.Second, Transport: &http.Transport{MaxConnsPerHost: 1}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "POST" || r.URL.Path != "/embedding" || r.URL.RawQuery != "" {
			w.WriteHeader(404)
			return
		}
		raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 4096))
		if err != nil {
			w.WriteHeader(413)
			return
		}
		vec, err := p.upstream(r.Context(), string(raw))
		if err != nil {
			w.WriteHeader(503)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		io.WriteString(w, vec)
	})
}
func (p *OpenRouter) upstream(ctx context.Context, text string) (string, error) {
	if len(text) == 0 || len(text) > 4096 {
		return "", errors.New("embedding input outside limit")
	}
	p.mu.Lock()
	minute := time.Now().Unix() / 60
	if minute != p.window {
		p.window = minute
		p.used = 0
	}
	if p.used >= 20 {
		p.mu.Unlock()
		return "", errors.New("embedding rate exhausted")
	}
	p.used++
	p.mu.Unlock()
	// Only the embedding adapter loads its mounted secret, after scope selection.
	file, err := os.Open(p.secretFile)
	if err != nil {
		return "", errors.New("embedding credential unavailable")
	}
	raw, err := io.ReadAll(io.LimitReader(file, 1025))
	file.Close()
	token := strings.TrimSpace(string(raw))
	if err != nil || len(raw) > 1024 || token == "" || strings.ContainsAny(token, " \r\n\t") {
		return "", errors.New("invalid embedding credential")
	}
	body, _ := json.Marshal(map[string]any{"model": embeddingModel, "input": text, "dimensions": Width, "encoding_format": "float",
		"provider": map[string]any{"only": []string{"OpenAI"}, "allow_fallbacks": false, "require_parameters": true, "data_collection": "deny", "zdr": true}})
	req, err := http.NewRequestWithContext(ctx, "POST", embeddingEndpoint, bytes.NewReader(body))
	if err != nil {
		return "", err
	}
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := p.client.Do(req)
	if err != nil {
		return "", errors.New("embedding transport failed")
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return "", errors.New("embedding provider rejected request")
	}
	raw, err = io.ReadAll(io.LimitReader(resp.Body, 32769))
	if err != nil || len(raw) > 32768 {
		return "", errors.New("invalid embedding response")
	}
	var result struct {
		Model string
		Data  []struct {
			Index     *int
			Embedding []float64
		}
	}
	if json.Unmarshal(raw, &result) != nil || result.Model != embeddingModel || len(result.Data) != 1 || result.Data[0].Index == nil || *result.Data[0].Index != 0 || len(result.Data[0].Embedding) != Width {
		return "", errors.New("embedding identity or dimension mismatch")
	}
	norm := 0.
	out := make([]string, Width)
	for i, v := range result.Data[0].Embedding {
		if math.IsNaN(v) || math.IsInf(v, 0) || math.Abs(v) > math.MaxFloat32 {
			return "", errors.New("invalid embedding component")
		}
		norm += v * v
		out[i] = strconv.FormatFloat(v, 'g', -1, 32)
	}
	if norm == 0 {
		return "", errors.New("empty embedding vector")
	}
	return "[" + strings.Join(out, ",") + "]", nil
}
