#!/usr/bin/env bash
# Test only a new private Postgres cluster. No Docker or existing database.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-store}" in probe|store|evidence) ;; *) echo "usage: bash scripts/check_t02.sh [probe|store|evidence]" >&2; exit 2;; esac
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
if [ "${1:-}" = probe ]; then
    .venv/bin/python -B -m migration.t26_probe
    exit 0
fi
.venv/bin/python -B -m migration.upgrade
export PGDATABASE=nusa PGUSER=nusa PGPASSWORD="$NUSA_POSTGRES_PASSWORD" PGHOST=127.0.0.1 PGSSLMODE=disable
unset PGHOSTADDR
export NUSA_T02_TEST=1
psql -X -v ON_ERROR_STOP=1 -c "CREATE TABLE public.t02_test_cluster AS SELECT 1 AS marker"
go -C services test -race -count=1 -v ./internal/store
if [[ ${1:-} == evidence ]]; then
    export NUSA_ARTIFACT_DIR=$d/private NUSA_RETENTION_DAYS=30 NUSA_T03_TEST=write
    go -C services test -count=1 -race -v -run "^TestWorkerBrokerGateway$" ./internal/health
    mkdir -m 700 "$NUSA_ARTIFACT_DIR"
    go -C services test -race -count=1 -v ./internal/evidence
fi
pg_ctl -D "$d/db" -m fast -w restart -l "$d/pg.log"
if [[ ${1:-} == evidence ]]; then
    NUSA_T03_TEST=restart go -C services test -race -count=1 -v ./internal/evidence
fi
psql -XAt -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM public.approvals a JOIN public.runs r ON a.run_id=r.id
    WHERE a.status='HOLD' AND r.status='waiting_approval'" | grep -x 1
psql -X -v ON_ERROR_STOP=1 -c "DROP TABLE public.t02_test_cluster"
pg_dump -Fc -f "$d/synthetic.dump"
export PGUSER=postgres PGPASSWORD="$POSTGRES_ADMIN_PASSWORD"
createdb -O nusa restored
pg_restore --exit-on-error -d restored "$d/synthetic.dump"
.venv/bin/python -B - <<'PY'
import psycopg
from psycopg import sql
from backend.schema_readiness import SCHEMA_READY


def snapshot(database):
    with psycopg.connect(dbname=database) as connection:
        assert connection.execute(SCHEMA_READY).fetchone() == (True,)
        tables = connection.execute("""
            SELECT schemaname,tablename FROM pg_tables
            WHERE schemaname IN ('public','gateway_t09') ORDER BY 1,2
        """).fetchall()
        result = {}
        for schema, name in tables:
            query = sql.SQL("""
                SELECT count(*), md5(coalesce(string_agg(to_jsonb(t)::text, '' ORDER BY to_jsonb(t)::text),''))
                FROM {}.{} t
            """).format(sql.Identifier(schema), sql.Identifier(name))
            result[schema, name] = connection.execute(query).fetchone()
        return result


before = snapshot("nusa")
assert before == snapshot("restored")
print("restore matched", len(before), "tables and", sum(v[0] for v in before.values()), "rows")
PY
