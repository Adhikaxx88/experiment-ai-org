#!/usr/bin/env bash
# Run existing gate commands; never publish a GitHub check or install dependencies.
set -euo pipefail
umask 077

usage() {
    printf '%s\n' \
        'Usage: bash local-preflight.sh rust <exact-head-sha>' \
        '       bash local-preflight.sh {t22|t23} <exact-head-sha>' \
        '       bash local-preflight.sh t06-gateway-unit <exact-head-sha>' \
        '       bash local-preflight.sh t25 <exact-head-sha> --isolated-disposable-docker' \
        'Run from the target checkout. See the local preflight section in docs/development-guide.md.' >&2
    exit 2
}

(( $# >= 2 )) || usage
gate=$1
expected=$2
[[ $expected =~ ^[0-9a-f]{40}$ ]] || usage
case "$gate" in
    rust|t22|t23|t06-gateway-unit) (( $# == 2 )) || usage ;;
    t25) [[ $# == 3 && $3 == --isolated-disposable-docker ]] || usage ;;
    *) usage ;;
esac

[[ $(uname -s) == Linux ]] || { echo 'BLOCKED: use a disposable Linux VM' >&2; exit 2; }
export GIT_NO_REPLACE_OBJECTS=1
# Run tools on the target checkout, but take the verifier from the trusted runner.
runner_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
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
trap 'exit 130' INT
trap 'exit 143' TERM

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
    python3 -I -B "$runner_dir/verify-local-preflight.py" "$expected"
}
pin_reference() {
    local name=$1 expected_blob=$2
    local path="scripts/preflight-reference/$name.snapshot" actual
    if ! actual=$(git rev-parse --verify "HEAD:$path" 2>/dev/null); then
        # Historical target checkouts still carry the active definition.
        # A present but mismatched snapshot must never fall back.
        path=".github/workflows/$name"
        actual=$(git rev-parse --verify "HEAD:$path") || block "missing gate reference: $name"
    fi
    [[ $actual == "$expected_blob" ]] || block "gate reference changed: $path; review commands before running"
    printf 'GATE_REFERENCE_BLOB=%s %s\n' "$actual" "$path"
}

cd "$root"
command -v python3 >/dev/null || block "Python 3 required for raw checkout verification"
command -v timeout >/dev/null || block "GNU timeout required"
check_checkout || block "checkout does not match the requested SHA, clean index, or raw tree"
printf 'HEAD=%s\nUTC_START=%s\n' "$expected" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
git --version
uname -sm

if [[ $gate == rust ]]; then
    pin_reference rust-preflight.yml 1b320a78e3ffe6af1d4a223812df65439e7dfbd3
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
        # The hosted matrix gives each workspace 20 minutes, and later steps
        # do not run if an earlier command in that workspace fails.
        timeout --kill-after=10s 20m bash -e -u -o pipefail -c "$(declare -f run)"$'\n''
            manifest=$1
            run git ls-files --error-unmatch -- ":(literal)${manifest%/*}/Cargo.lock"
            run cargo fmt --manifest-path "$manifest" --all -- --check
            run cargo test --manifest-path "$manifest" --workspace --locked
            run cargo clippy --manifest-path "$manifest" --workspace --locked --all-targets -- -D warnings
        ' local-preflight "$MANIFEST" || {
            rc=$?
            printf 'MANIFEST_EXIT=%s %s\n' "$rc" "$MANIFEST"
            failures=$((failures + 1))
        }
    done
    (( failures == 0 )) || fail "$failures command(s) failed; check logs for missing offline dependency cache"
elif [[ $gate == t22 || $gate == t23 ]]; then
    if [[ $gate == t22 ]]; then
        pin_reference t22-evaluation.yml 137859f3fc020fd15b3535a95b87a5d82e98fba3
    else
        pin_reference t23-experiments.yml 14b20f84e2874bf40f443b992b22b66f3cb85a41
    fi
    mkdir "$scratch/home" "$scratch/tmp"
    # Drop provider variables and user Python packages; direct temp files outside checkout.
    isolated=(env -i "PATH=$PATH" "HOME=$scratch/home" "TMPDIR=$scratch/tmp"
        PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 LC_ALL=C)
    "${isolated[@]}" python3 -I -B -S -c 'import sys, unittest; sys.exit(sys.version_info < (3, 10))' \
        || block "Python 3.10 or newer with unittest required"
    run "${isolated[@]}" python3 --version || block "Python version unavailable"
    # The archived jobs use these exact unittest modules. Use the result object
    # so a skipped, expected-failure, or empty suite cannot appear successful.
    run timeout --kill-after=10s 5m "${isolated[@]}" python3 -I -B -S - "$gate" "$scratch/unittest-complete" <<'PY' || fail "$gate unittest gate did not pass"
from pathlib import Path
import sys
import unittest

gate = sys.argv[1]
modules = ["benchmarks.evaluation.test_records"]
if gate == "t23":
    modules.insert(0, "benchmarks.experiments.test_controlled")
sys.path.insert(0, ".")  # Explicitly use the already-verified checkout.
print(f"UNITTEST_MODULES={','.join(modules)}", flush=True)
runs = skips = expected_failures = 0
passed = True
for module in modules:
    suite = unittest.TestLoader().loadTestsFromName(module)
    discovered = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"UNITTEST_MODULE={module} DISCOVERED={discovered} RUN={result.testsRun} "
          f"SKIPS={len(result.skipped)} EXPECTED_FAILURES={len(result.expectedFailures)}",
          flush=True)
    runs += result.testsRun
    skips += len(result.skipped)
    expected_failures += len(result.expectedFailures)
    if not (result.wasSuccessful() and result.testsRun == discovered >= 2
            and not result.skipped and not result.expectedFailures):
        passed = False
print(f"UNITTEST_RUN={runs} SKIPS={skips} EXPECTED_FAILURES={expected_failures}", flush=True)
if not passed:
    sys.exit(1)
# A child that exits early with status 0 did not complete the gate.
Path(sys.argv[2]).write_text("COMPLETE", encoding="ascii")
PY
    [[ -f "$scratch/unittest-complete" && $(<"$scratch/unittest-complete") == COMPLETE ]] \
        || fail "$gate unittest runner exited without completing the suites"
elif [[ $gate == t06-gateway-unit ]]; then
    pin_reference t06-acceptance.yml 0ca033e736dda6e3e421d658463c6962ae5cf8ad
    echo 'SCOPE=T06 gateway unit subset only; excludes Docker, PostgreSQL and other jobs'
    command -v go >/dev/null && command -v python3.12 >/dev/null && command -v gcc >/dev/null \
        || block 'Go 1.26+, Python 3.12 and GCC required'
    modcache=${NUSA_PREFLIGHT_GOMODCACHE:-}
    [[ $modcache == /* && -d $modcache ]] \
        || block 'set NUSA_PREFLIGHT_GOMODCACHE to a prepared disposable Go module cache'
    modcache=$(cd -- "$modcache" && pwd -P) || block 'cannot open Go module cache'
    case "$modcache/" in "$root/"*) block 'Go module cache must be outside checkout' ;; esac
    mkdir "$scratch/home" "$scratch/tmp" "$scratch/gocache" "$scratch/pycache"
    isolated=(env -i "PATH=$PATH" "HOME=$scratch/home" "TMPDIR=$scratch/tmp" LC_ALL=C
        "GOTOOLCHAIN=local" "GOWORK=off" "GOPROXY=off" "GOSUMDB=off" "GOENV=off"
        "GOFLAGS=-mod=readonly" "CGO_ENABLED=1" "CC=gcc" "GOMODCACHE=$modcache"
        "GOCACHE=$scratch/gocache" "PYTHONDONTWRITEBYTECODE=1" "PYTHONNOUSERSITE=1")
    version=$("${isolated[@]}" go version) || block 'genuine local Go compiler unavailable'
    [[ $version =~ ^go[[:space:]]version[[:space:]]go1\.([0-9]+)\.([0-9]+)[[:space:]]linux/ ]] \
        && (( BASH_REMATCH[1] >= 26 )) || block 'Go 1.26+ Linux release toolchain required'
    printf '%s\n' "$version"
    "${isolated[@]}" python3.12 -I -B -S -c 'import sys, unittest; sys.exit(sys.version_info[:2] != (3, 12))' \
        || block 'Python 3.12 with unittest required'
    run "${isolated[@]}" python3.12 --version || block 'Python version unavailable'
    pkgs=(./internal/providers ./cmd/subscription-gateway ./internal/quota)
    # Resolve required dependencies without network or worktree mutation first.
    run timeout --kill-after=10s 2m "${isolated[@]}" go -C services list -test -deps "${pkgs[@]}" \
        || block 'offline Go test dependencies cannot be resolved'
    printf 'RUN go -C services test -json -race -count=1 %s\n' "${pkgs[*]}"
    rc=0
    timeout --kill-after=10s 15m "${isolated[@]}" go -C services test -json -race -count=1 "${pkgs[@]}" \
        >"$scratch/go-test.json" || rc=$?
    cat -- "$scratch/go-test.json"
    (( rc == 0 )) || fail "Go gateway race subset failed (exit $rc)"
    run "${isolated[@]}" python3.12 -I -B -S - "$scratch/go-test.json" <<'PY' || fail 'Go gateway test evidence incomplete'
import json
import sys

prefix = "github.com/Adhikaxx88/Nusa-AI-Organization/services/"
minimum = {prefix + "internal/providers": 13,
           prefix + "cmd/subscription-gateway": 2,
           prefix + "internal/quota": 1}
db_excluded = {("internal/quota", name) for name in (
    "TestQuotaLedger", "TestQuotaPersistentWrite",
    "TestQuotaPersistentRead", "TestQuotaGatewaySeed")}
passed = {package: set() for package in minimum}
completed = set()
excluded = set()
valid = True
with open(sys.argv[1], encoding="utf-8") as stream:
    for line in stream:
        event = json.loads(line)
        package, test, action = (event.get(k) for k in ("Package", "Test", "Action"))
        if action == "fail":
            valid = False
        if package not in minimum:
            continue
        if action == "pass":
            if not test:
                completed.add(package)
            elif "/" not in test:
                passed[package].add(test)
        if action == "skip":
            pair = (package.removeprefix(prefix), test)
            if pair in db_excluded:
                excluded.add(pair)
            else:
                valid = False
for package, tests in passed.items():
    print(f"GO_PACKAGE={package} TOP_LEVEL_PASS={len(tests)}", flush=True)
for package, test in sorted(excluded):
    print(f"GO_DB_EXCLUDED={package}/{test}", flush=True)
sys.exit(not (valid and completed == set(minimum) and excluded == db_excluded
              and all(len(tests) >= minimum[package] for package, tests in passed.items())))
PY
    run timeout --kill-after=10s 5m "${isolated[@]}" go -C services vet "${pkgs[@]}" \
        || fail 'Go gateway vet failed'
    run timeout --kill-after=10s 5m "${isolated[@]}" python3.12 -I -B -S - "$scratch/gateway-python-complete" <<'PY' \
        || fail 'Python gateway unittest failed'
from pathlib import Path
import sys
import unittest

sys.path.insert(0, ".")
minimum = {"tests.subscription_gateway.test_server": 5,
           "tests.subscription_gateway.test_integration": 4}
for module, count in minimum.items():
    suite = unittest.TestLoader().loadTestsFromName(module)
    discovered = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"UNITTEST_MODULE={module} DISCOVERED={discovered} RUN={result.testsRun} "
          f"SKIPS={len(result.skipped)} EXPECTED_FAILURES={len(result.expectedFailures)}",
          flush=True)
    if not (result.wasSuccessful() and result.testsRun == discovered >= count
            and not result.skipped and not result.expectedFailures):
        sys.exit(1)
Path(sys.argv[1]).write_text("COMPLETE", encoding="ascii")
PY
    [[ -f "$scratch/gateway-python-complete" && $(<"$scratch/gateway-python-complete") == COMPLETE ]] \
        || fail 'Python gateway unittest exited without completing the suites'
    run timeout --kill-after=10s 1m "${isolated[@]}" "PYTHONPYCACHEPREFIX=$scratch/pycache" \
        python3.12 -m py_compile scripts/check_t06.py scripts/check_t01.py scripts/check_t07.py \
        || fail 'Python gateway script compilation failed'
    run timeout --kill-after=10s 1m "${isolated[@]}" python3.12 -B -s scripts/verify_docs.py \
        || fail 'Docs validation failed'
else
    pin_reference t25-offline-worker.yml 494081a422948f11d1f6d81e3272071458d80383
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
    timeout 30s "${isolated[@]}" docker info --format '{{.ServerVersion}}' || block "disposable local Docker daemon unavailable"
    printf 'RUN python -m tests.e2e.offline_worker (isolated environment)\n'
    timeout --kill-after=10s 30m "${isolated[@]}" python -m tests.e2e.offline_worker || {
        rc=$?
        fail "T25 browser fixture failed (command exit $rc); destroy the disposable VM"
    }
fi

check_checkout || fail "checkout changed during execution; evidence is not tied to the intended SHA"
outcome=PASS
