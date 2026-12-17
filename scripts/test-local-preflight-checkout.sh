#!/usr/bin/env bash
# Synthetic unit of evidence: no project code, Rust, Docker or network needed.
set -euo pipefail
verifier=$(cd "$(dirname "$0")" && pwd -P)/verify-local-preflight.py
temp=$(mktemp -d /tmp/nusa-preflight-checkout-test.XXXXXXXX)
trap 'rm -rf -- "$temp"' EXIT
cd "$temp"
git init -q
git config user.name 'Local preflight test'
git config user.email 'fixture@example.invalid'
printf 'original\n' > tracked.txt
printf 'tracked.txt filter=fixture\n' > .gitattributes
git add tracked.txt .gitattributes
git -c core.hooksPath=/dev/null commit -qm fixture
head=$(git rev-parse HEAD)
verify() {
    python3 -I -B "$verifier" "$head"
}
reject() {
    if out=$(verify 2>&1); then
        echo 'Unexpected PASS for altered checkout' >&2
        exit 1
    fi
    grep -Fq "$1" <<<"$out"
}
verify
git update-index --assume-unchanged tracked.txt
printf 'changed invisibly\n' > tracked.txt
test -z "$(git status --porcelain)"
reject 'non-ordinary index entry'
git update-index --no-assume-unchanged tracked.txt
printf 'original\n' > tracked.txt
git update-index --skip-worktree tracked.txt
reject 'non-ordinary index entry'
git update-index --no-skip-worktree tracked.txt

git config filter.fixture.clean 'sed s/filtered/original/'
printf 'filtered\n' > tracked.txt
git add tracked.txt
test -z "$(git status --porcelain)"
reject 'raw Git blob mismatch'
git config --unset filter.fixture.clean
printf 'original\n' > tracked.txt

# A filemode-disabled checkout can appear clean even when executable differs.
git config core.fileMode false
chmod u+x tracked.txt
test -z "$(git status --porcelain)"
reject 'executable mode mismatch'
echo 'Local checkout verification regression: PASS'
