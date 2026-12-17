#!/bin/sh
# Exercises the same production SELECTs in a fresh single-user PostgreSQL cluster.
# This alternative opens no sockets. It does not test client protocol/row decoding.
set -eu
cd "$(dirname "$0")/.."
umask 077
scratch=$(mktemp -d /tmp/nusa-pg-sql.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
initdb -D "$scratch/data" -U nusa_fixture_bootstrap --auth-local=reject --auth-host=reject --no-locale >"$scratch/init.log" 2>&1 || { cat "$scratch/init.log"; exit 1; }
{
    cat tests/fixture.sql
    printf '\nCREATE FUNCTION public.read_project(uuid, uuid) RETURNS TABLE (project_id uuid, name text)\nLANGUAGE SQL STABLE AS $fn$\n'
    cat src/project.sql
    printf '$fn$;\n\nCREATE FUNCTION public.read_run(uuid, uuid, uuid) RETURNS TABLE (project_id uuid, id uuid, status text, state_version integer)\nLANGUAGE SQL STABLE AS $fn$\n'
    cat src/run.sql
    printf '$fn$;\n\n'
    cat tests/assert.sql
} >"$scratch/test.sql"
postgres --single -j -D "$scratch/data" postgres <"$scratch/test.sql" >"$scratch/sql.log" 2>&1 || { cat "$scratch/sql.log"; exit 1; }
if grep -Eq 'ERROR:|FATAL:|PANIC:' "$scratch/sql.log" || ! grep -Fq 'nusa_pg_scope_ok' "$scratch/sql.log"; then
    cat "$scratch/sql.log"
    exit 1
fi
echo 'PostgreSQL SQL scope checks passed'

