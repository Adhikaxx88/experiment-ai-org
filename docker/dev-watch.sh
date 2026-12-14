#!/bin/sh
# Poll the small source allowlist. Docker Desktop may not forward file events.
set -eu
bin=${TMPDIR:-/tmp}/service
child=
stop_child() {
    if [ -n "$child" ]; then
        kill "$child" 2>/dev/null || true
        wait "$child" 2>/dev/null || true
        child=
    fi
}
trap 'exit 0' TERM INT
trap stop_child EXIT

fingerprint() {
    if [ "$1" = worker ]; then
        sha256sum worker/service.py
    else
        if [ "$1" = subscription-gateway ]; then
            find "cmd/$1" internal/health internal/providers -type f -name '*.go' -exec sha256sum {} \; | sort
        else
            find "cmd/$1" internal/health -type f -name '*.go' -exec sha256sum {} \; | sort
        fi
    fi
}

last=
while :; do
    current=$(fingerprint "$1") || current=
    if [ -n "$current" ] && [ "$current" != "$last" ]; then
        last=$current
        if [ "$1" = worker ]; then
            stop_child
            python -B -m worker.service &
            child=$!
            echo "dev: worker started (pid $child)"
        elif go build -buildvcs=false -mod=readonly -o "$bin.next" "./cmd/$1"; then
            # Leave the last good binary running until a replacement compiles.
            stop_child
            mv "$bin.next" "$bin"
            "$bin" &
            child=$!
            echo "dev: $1 rebuilt and started (pid $child)"
        else
            echo "Build failed for $1. Waiting for a source change." >&2
        fi
    fi
    sleep 1
done
