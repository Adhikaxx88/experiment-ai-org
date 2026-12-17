#!/usr/bin/env bash
# Run existing gate commands; never publish a GitHub check or install dependencies.
set -euo pipefail
umask 077

usage() {
    printf '%s\n' \
        'Usage: bash local-preflight.sh rust <exact-head-sha>' \
        '       bash local-preflight.sh t25 <exact-head-sha> --isolated-disposable-docker' \
        'Run from the target checkout. See docs/local-preflight.md.' >&2
    exit 2
}

(( $# >= 2 )) || usage
gate=$1
expected=$2
[[ $expected =~ ^[0-9a-f]{40}$ ]] || usage
case "$gate" in
    rust) (( $# == 2 )) || usage ;;
    t25) [[ $# == 3 && $3 == --isolated-disposable-docker ]] || usage ;;
    *) usage ;;
esac

root=$(git rev-parse --show-toplevel) || { echo 'BLOCKED: not a Git checkout' >&2; exit 2; }
root=$(cd -- "$root" && pwd -P)
scratch_parent=${NUSA_PREFLIGHT_SCRATCH:-/tmp}
[[ $scratch_parent == /* ]] || { echo 'BLOCKED: scratch parent must be absolute' >&2; exit 2; }
scratch_parent=$(cd -- "$scratch_parent" && pwd -P) || exit 2
case "$scratch_parent/" in
    "$root/"*) echo 'BLOCKED: scratch must be outside checkout' >&2; exit 2 ;;
esac
scratch=$(mktemp -d "$scratch_parent/nusa-local-preflight.XXXXXXXX")
log="$scratch/evidence.log"
printf 'Private evidence: %s\n' "$log"
exec 3>&1
exec >"$log" 2>&1
outcome=BLOCKED
finish() {
    local rc=$?
    if (( rc != 0 && rc != 2 )); then outcome=FAIL; fi
    printf 'RESULT=%s GATE=%s EXPECTED_HEAD=%s EXIT=%s\n' "$outcome" "$gate" "$expected" "$rc"
    printf 'Local %s: %s (exit %s). Evidence: %s\n' "$gate" "$outcome" "$rc" "$log" >&3
}
trap finish EXIT

block() {
    printf 'BLOCKED: %s\n' "$*" >&2
    exit 2
}
fail() {
    outcome=FAIL
    printf 'FAIL: %s\n' "$*" >&2
    exit 1
}
run() {
    printf 'RUN'
    printf ' %q' "$@"
    printf '\n'
    "$@"
}
check_checkout() {
    local actual dirty
    actual=$(git rev-parse --verify HEAD) || return 1
    [[ $actual == "$expected" ]] || return 1
    dirty=$(git status --porcelain=v1 --untracked-files=all --ignored) || return 1
    [[ -z "$dirty" ]]
}
pin_workflow() {
    local actual
    actual=$(git rev-parse --verify "HEAD:$1") || block "missing workflow $1"
    [[ $actual == "$2" ]] || block "workflow changed: $1; review gate commands before running"
    printf 'WORKFLOW_BLOB=%s %s\n' "$actual" "$1"
}

cd "$root"
check_checkout || block "checkout does not match the requested SHA or has tracked, untracked, or ignored changes"
printf 'HEAD=%s\nUTC_START=%s\n' "$expected" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
git --version
uname -sm

if [[ $gate == rust ]]; then
    pin_workflow .github/workflows/rust-preflight.yml 1b320a78e3ffe6af1d4a223812df65439e7dfbd3
    command -v cargo >/dev/null && command -v rustc >/dev/null || block "install pinned Rust beforehand"
    export RUSTUP_TOOLCHAIN=1.90.0 CARGO_NET_OFFLINE=true
    export CARGO_TARGET_DIR="$scratch/target"
    version=$(rustc --version) || block "Rust 1.90.0 unavailable"
    [[ $version == 'rustc 1.90.0 '* ]] || block "expected Rust 1.90.0"
    printf '%s\n' "$version"
    run cargo --version || block "Cargo unavailable"
    run cargo fmt --version || block "Rustfmt unavailable"
    run cargo clippy --version || block "Clippy unavailable"

    git ls-files -z -- rust/Cargo.toml ':(glob)rust/components/*/Cargo.toml' >"$scratch/manifests"
    mapfile -d '' -t manifests <"$scratch/manifests"
    (( ${#manifests[@]} > 0 )) || block "no tracked Rust manifests; not a passing gate"
    printf 'MANIFEST_COUNT=%s\n' "${#manifests[@]}"
    failures=0
    for MANIFEST in "${manifests[@]}"; do
        printf 'MANIFEST=%s\n' "$MANIFEST"
        if ! run git ls-files --error-unmatch -- ":(literal)${MANIFEST%/*}/Cargo.lock"; then
            failures=$((failures + 1))
            continue
        fi
        run cargo fmt --manifest-path "$MANIFEST" --all -- --check || failures=$((failures + 1))
        run cargo test --manifest-path "$MANIFEST" --workspace --locked || failures=$((failures + 1))
        run cargo clippy --manifest-path "$MANIFEST" --workspace --locked --all-targets -- -D warnings \
            || failures=$((failures + 1))
    done
    (( failures == 0 )) || fail "$failures command(s) failed; check logs for missing offline dependency cache"
else
    pin_workflow .github/workflows/t25-offline-worker.yml 494081a422948f11d1f6d81e3272071458d80383
    [[ $(uname -s) == Linux ]] || block "T25 local runner requires a disposable Linux VM"
    command -v docker >/dev/null || block "Docker CLI unavailable"
    command -v python >/dev/null || block "Python 3.12 unavailable"
    [[ -S /var/run/docker.sock ]] || block "disposable VM local Docker socket unavailable"
    browser_path=${PLAYWRIGHT_BROWSERS_PATH:-}
    [[ $browser_path == /* && -d $browser_path ]] || block "set PLAYWRIGHT_BROWSERS_PATH to a preinstalled Chromium cache"
    mkdir "$scratch/home" "$scratch/docker"
    # Do not inherit provider/API keys, Docker credentials, or deployment settings.
    isolated=(env -i "PATH=$PATH" "HOME=$scratch/home" "DOCKER_CONFIG=$scratch/docker"
        "DOCKER_HOST=unix:///var/run/docker.sock" "PLAYWRIGHT_BROWSERS_PATH=$browser_path"
        "PYTHONDONTWRITEBYTECODE=1" LC_ALL=C)
    "${isolated[@]}" python -c 'import sys; assert sys.version_info[:2] == (3, 12); from playwright.sync_api import sync_playwright' \
        || block "Python 3.12 with Playwright unavailable"
    "${isolated[@]}" docker compose version || block "system Docker Compose unavailable"
    "${isolated[@]}" docker info --format '{{.ServerVersion}}' || block "disposable local Docker daemon unavailable"
    printf 'RUN python -m tests.e2e.offline_worker (isolated environment)\n'
    "${isolated[@]}" python -m tests.e2e.offline_worker || fail "T25 browser fixture failed"
fi

check_checkout || fail "checkout changed during execution; evidence is not tied to the intended SHA"
outcome=PASS
