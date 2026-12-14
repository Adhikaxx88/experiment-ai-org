// Package telemetry implements local W3C trace context without an exporter.
// Never log URLs, headers, remote exception text or request/response bodies.
package telemetry

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"log/slog"
	"net/http"
	"os"
	"path"
	"regexp"
	"runtime/debug"
	"strings"
	"time"
)

type traceKey struct{}
type span struct{ trace, id, parent, flags string }

var parentFormat = regexp.MustCompile(`^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$`)
var local = slog.New(slog.NewJSONHandler(os.Stderr, nil))

var service = func() string {
	if info, ok := debug.ReadBuildInfo(); ok {
		return path.Base(info.Path)
	}
	return "go"
}()

func nonce(size int) string {
	b := make([]byte, size)
	for {
		rand.Read(b)
		if !allZero(b) {
			return hex.EncodeToString(b)
		}
	}
}
func allZero(b []byte) bool {
	for _, v := range b {
		if v != 0 {
			return false
		}
	}
	return true
}

func FromParent(ctx context.Context, raw string) context.Context {
	s := span{id: nonce(8), flags: "01"}
	p := parentFormat.FindStringSubmatch(raw)
	if p != nil && strings.Trim(p[1], "0") != "" && strings.Trim(p[2], "0") != "" {
		s.trace, s.parent, s.flags = p[1], p[2], p[3]
	} else {
		s.trace = nonce(16)
	}
	return context.WithValue(ctx, traceKey{}, s)
}

func ID(ctx context.Context) string {
	s, _ := ctx.Value(traceKey{}).(span)
	return s.trace
}

func Header(ctx context.Context) string {
	s, ok := ctx.Value(traceKey{}).(span)
	if !ok {
		return ""
	}
	return "00-" + s.trace + "-" + s.id + "-" + s.flags
}

func HTTP(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		var parent string
		if values := r.Header.Values("Traceparent"); len(values) == 1 {
			parent = values[0]
		}
		ctx := FromParent(r.Context(), parent)
		s := ctx.Value(traceKey{}).(span)
		w.Header().Set("Traceparent", Header(ctx))
		response := &recorder{ResponseWriter: w, status: 200}
		next.ServeHTTP(response, r.WithContext(ctx))
		local.Info("http.server", "service", service, "trace_id", s.trace, "span_id", s.id, "parent_span_id", s.parent,
			"status", response.status, "duration_us", time.Since(start).Microseconds())
	})
}

type recorder struct {
	http.ResponseWriter
	status int
}

func (r *recorder) WriteHeader(code int) { r.status = code; r.ResponseWriter.WriteHeader(code) }

// Unwrap lets ResponseController apply a bounded deadline to long model calls.
func (r *recorder) Unwrap() http.ResponseWriter { return r.ResponseWriter }
