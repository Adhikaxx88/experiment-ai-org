// Package health serves the two infrastructure endpoints shared by Nusa services.
package health

import (
	"context"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"os"
	"time"

	"github.com/Adhikaxx88/Nusa-AI-Organization/services/internal/telemetry"
)

type Check func(context.Context) bool

func handler(ready Check) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		io.WriteString(w, `{"status":"ok"}`)
	})
	mux.HandleFunc("GET /ready", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
		defer cancel()
		w.Header().Set("Content-Type", "application/json")
		if ready != nil && !ready(ctx) {
			w.WriteHeader(http.StatusServiceUnavailable)
			io.WriteString(w, `{"detail":"Service not ready"}`)
			return
		}
		io.WriteString(w, `{"status":"ok"}`)
	})
	return telemetry.HTTP(mux)
}

var client = &http.Client{
	Timeout:       3 * time.Second,
	Transport:     &http.Transport{IdleConnTimeout: 30 * time.Second},
	CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
}

// Probe is used both by Docker and by the broker for its private dependencies.
func Probe(ctx context.Context, base string) bool {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, base+"/ready", nil)
	if err != nil {
		return false
	}
	if parent := telemetry.Header(ctx); parent != "" {
		req.Header.Set("Traceparent", parent)
	}
	resp, err := client.Do(req)
	if err != nil {
		return false
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return false
	}
	payload, err := io.ReadAll(io.LimitReader(resp.Body, 1025))
	var body struct{ Status string }
	return err == nil && len(payload) <= 1024 && json.Unmarshal(payload, &body) == nil && body.Status == "ok"
}

// A nil check is appropriate only for a standalone service without dependencies.
func Run(ready Check) { RunWith(ready,nil) }

// RunWith adds the service-authenticated quota boundary to Broker only.
func RunWith(ready Check, quotaHandler http.Handler) {
	RunWithActions(ready,quotaHandler,nil)
}

// RunWithActions keeps the worker endpoint separate from the gateway service-token boundary.
func RunWithActions(ready Check, quotaHandler, actions http.Handler) {
	port := os.Getenv("PORT")
	if port == "" {
		log.Fatal("PORT is required")
	}
	if len(os.Args) == 2 && os.Args[1] == "probe" {
		if !Probe(context.Background(), "http://127.0.0.1:"+port) {
			os.Exit(1)
		}
		return
	}
	var h http.Handler=handler(ready)
	if quotaHandler!=nil || actions!=nil {
		mux:=http.NewServeMux()
		if quotaHandler!=nil { mux.Handle("/internal/v1/quota/",telemetry.HTTP(quotaHandler)) }
		if actions!=nil { mux.Handle("/internal/v1/offline/step",telemetry.HTTP(actions)); mux.Handle("/internal/v1/actions",telemetry.HTTP(actions)); mux.Handle("/internal/v1/heartbeat",telemetry.HTTP(actions)); mux.Handle("/internal/v1/cancel-task",telemetry.HTTP(actions)) }
		mux.Handle("/",h)
		h=mux
	}
	server := http.Server{
		Addr:              ":" + port,
		Handler:           h,
		ReadTimeout: 5*time.Second,
		MaxHeaderBytes: 16384,
		ReadHeaderTimeout: 3 * time.Second,
		WriteTimeout:      5 * time.Second,
		IdleTimeout:       30 * time.Second,
	}
	log.Fatal(server.ListenAndServe())
}
