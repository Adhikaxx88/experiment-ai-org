#!/bin/sh
set -eu
umask 077
export NUSA_SANDBOX_REPOSITORY=/sandbox/repo
export NUSA_SANDBOX_WORKSPACE=/sandbox/tasks
export NUSA_SANDBOX_GUEST=/app/domain-guest.wasm
mkdir -p "$NUSA_SANDBOX_WORKSPACE"
if [ ! -d "$NUSA_SANDBOX_REPOSITORY/.git" ]; then
  git init --quiet "$NUSA_SANDBOX_REPOSITORY"
  git -C "$NUSA_SANDBOX_REPOSITORY" -c user.name=Sandbox -c user.email=sandbox@localhost commit --allow-empty -qm "Offline domain pack base"
fi
NUSA_SANDBOX_REVISION=$(git -C "$NUSA_SANDBOX_REPOSITORY" rev-parse --verify HEAD)
export NUSA_SANDBOX_REVISION
exec /service "$@"
