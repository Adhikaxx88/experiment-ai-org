#!/usr/bin/env bash
# Test only a new private Postgres cluster. No Docker or existing database.
set -euo pipefail
cd "$(dirname "$0")/../../.."
for key in "${!PG@}"; do unset "$key"; done
unset LANGSMITH_API_KEY LANGCHAIN_API_KEY
export LANGSMITH_TRACING=false NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
umask 077
d=$(mktemp -d)
cleanup() {
    if [[ -s "$d/db/postmaster.pid" ]]; then
        pg_ctl -D "$d/db" -m fast -w stop || return 1
    fi
    rm -rf -- "$d"
}
trap cleanup EXIT
export PGHOST=127.0.0.1 PGHOSTADDR=127.0.0.1 PGUSER=postgres PGDATABASE=postgres NUSA_POSTGRES_HOST=127.0.0.1 POSTGRES_ADMIN_USER=postgres
export PGPORT=$(python -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
export NUSA_POSTGRES_PORT=$PGPORT POSTGRES_ADMIN_PASSWORD=$(python -c 'import secrets;print(secrets.token_hex(24))')
export PGPASSWORD="$POSTGRES_ADMIN_PASSWORD" NUSA_POSTGRES_PASSWORD=$(python -c 'import secrets;print(secrets.token_hex(24))')
printf '%s\n' "$PGPASSWORD" > "$d/pass"
initdb -D "$d/db" --no-locale -E UTF8 -U postgres --auth-host=scram-sha-256 --auth-local=trust --pwfile="$d/pass" >"$d/init.log"
rm "$d/pass"
echo "unix_socket_directories = ''" >> "$d/db/postgresql.conf"
pg_ctl -D "$d/db" -l "$d/pg.log" -o "-h 127.0.0.1 -p $PGPORT" -w start
createdb litellm
.venv/bin/python -B -m migration.upgrade
export PGDATABASE=nusa PGUSER=nusa PGPASSWORD="$NUSA_POSTGRES_PASSWORD" PGHOST=127.0.0.1 PGSSLMODE=disable
unset PGHOSTADDR
unset POSTGRES_ADMIN_PASSWORD
psql -X -v ON_ERROR_STOP=1 -c "CREATE TABLE public.t04_test_cluster AS SELECT true AS marker"
export NUSA_ARTIFACT_DIR=$d/private
mkdir -m 700 "$NUSA_ARTIFACT_DIR"
go -C services build -race -o "$d/api" ./cmd/api
go -C services test -race -c -o "$d/seed" ./internal/api
case "${1:-api}" in
  api) python -B services/internal/api/acceptance.py "$d" ;;
  browser) python -B frontend/tests/workspace.py "$d" ;;
  *) echo "Use api or browser" >&2; exit 2 ;;
esac
