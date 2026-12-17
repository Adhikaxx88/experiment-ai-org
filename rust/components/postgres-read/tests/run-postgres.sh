#!/bin/sh
# Creates and destroys only a temp cluster. Does not use DATABASE_URL or open TCP.
set -eu
cd "$(dirname "$0")/.."
umask 077
scratch=$(mktemp -d /tmp/nusa-pg-read.XXXXXXXX)
cleanup() {
    pg_ctl -D "$scratch/data" -m immediate stop >/dev/null 2>&1 || true
    rm -rf -- "$scratch"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$scratch/socket"
initdb -D "$scratch/data" -U nusa_fixture_bootstrap --auth-local=trust --auth-host=reject --no-locale >"$scratch/init.log" 2>&1 || { cat "$scratch/init.log"; exit 1; }
pg_ctl -D "$scratch/data" -l "$scratch/server.log" \
    -o "-h '' -k $scratch/socket -c unix_socket_permissions=0700" -w start >/dev/null || { cat "$scratch/server.log"; exit 1; }
db() {
    env -i PATH="$PATH" psql -X -v ON_ERROR_STOP=1 -h "$scratch/socket" -U nusa_fixture_bootstrap "$@"
}
db -d postgres -c 'CREATE DATABASE nusa_pg_read_fixture'
db -d nusa_pg_read_fixture -f tests/fixture.sql
test_name=reads_scoped_rows_from_postgres_as_select_only_role
if NUSA_PG_READ_TEST_SOCKET="$scratch/socket" cargo test --locked "$@" --test postgres \
    -- --ignored --exact "$test_name" >"$scratch/test.log" 2>&1; then
    cat "$scratch/test.log"
    grep -Fqx "test $test_name ... ok" "$scratch/test.log"
else
    cat "$scratch/test.log"
    exit 1
fi
