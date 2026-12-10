#!/usr/bin/env bash
# Types-drift gate: does packages/database/database-types.ts still describe the
# schema that db/migrations produce?
#
# CI has no access to the production database, so this rebuilds the schema from
# the migration history in a throwaway container and generates types from that.
# Two consequences worth knowing:
#
#   * it proves "types match migrations", not "types match production". Hand-run
#     DDL on the primary is invisible here; only regenerating against the live
#     database catches that.
#   * the migration history is therefore load-bearing. A table that exists only
#     in production is invisible to this gate, and invisible to the generated
#     types: capture it in a migration if the web layer needs it (that migration
#     must also add grants and RLS — apps/engine/tests/test_migration_grants.py
#     enforces it), otherwise leave it out and let the engine own it.
#
# Usage:
#   scripts/check_types_drift.sh            # verify, exit 1 when types have drifted
#   scripts/check_types_drift.sh --write    # regenerate the committed file
#   scripts/check_types_drift.sh --keep     # leave the container up for inspection
#
# Requirements: docker, node (for the Supabase CLI), and an installed workspace
# (biome from node_modules is used so formatting matches the repo exactly).

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="$ROOT/packages/database/database-types.ts"
IMAGE="${DRIFT_IMAGE:-pgvector/pgvector:pg16}"
SUPABASE_CLI_VERSION="${SUPABASE_CLI_VERSION:-3.6.0}"
DB_NAME="${DRIFT_DB:-types_drift}"
DB_PASS="drift_only_not_a_secret"
CID="types-drift-$$"

WRITE=0
KEEP=0
for arg in "$@"; do
    case "$arg" in
        --write) WRITE=1 ;;
        --keep) KEEP=1 ;;
        -h|--help) sed -n '2,21p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "unknown argument: $arg" >&2; exit 2 ;;
    esac
done

command -v docker >/dev/null || { echo "FATAL: docker is required" >&2; exit 2; }
[ -x "$ROOT/node_modules/.bin/biome" ] || {
    echo "FATAL: biome is not installed — run pnpm install first" >&2
    exit 2
}

TMP_DIR="$(mktemp -d)"
cleanup() {
    rm -rf "$TMP_DIR"
    if [ "$KEEP" -eq 1 ]; then
        echo "[drift] container kept for inspection: $CID"
    else
        docker rm -f "$CID" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

echo "[drift] starting $IMAGE"
docker run -d --name "$CID" -p "127.0.0.1::5432" \
    -e POSTGRES_PASSWORD="$DB_PASS" -e POSTGRES_DB="$DB_NAME" "$IMAGE" >/dev/null \
    || { echo "FATAL: could not start the container" >&2; exit 2; }

# The entrypoint runs a temporary server during init and then restarts it.
# pg_isready reports ready against that temporary server, so require three
# consecutive successful queries instead.
ready=0
# Generous: initdb runs a temporary server, stops it, then starts the real one.
# On a loaded disk that handover has taken over three minutes here.
for _ in $(seq 1 300); do
    if docker exec "$CID" psql -U postgres -d "$DB_NAME" -tAc 'select 1' >/dev/null 2>&1; then
        ready=$((ready + 1))
        [ "$ready" -ge 3 ] && break
    else
        ready=0
    fi
    sleep 1
done
if [ "$ready" -lt 3 ]; then
    echo "FATAL: postgres never became ready" >&2
    docker logs "$CID" 2>&1 | tail -20 >&2
    exit 2
fi

HOST_PORT="$(docker port "$CID" 5432/tcp | head -1 | sed 's/.*://')"
[ -n "$HOST_PORT" ] || { echo "FATAL: could not resolve the published port" >&2; exit 2; }

# Supabase provides these; migrations assume they exist. search_path includes
# `extensions` because 20260127190000 moves the vector extension there and later
# migrations write VECTOR(n) unqualified.
if ! docker exec -i "$CID" psql -U postgres -d "$DB_NAME" -v ON_ERROR_STOP=1 -q <<SQL
create extension if not exists pgcrypto;
create extension if not exists "uuid-ossp";
create extension if not exists vector;
do \$\$ begin create role authenticated; exception when duplicate_object then null; end \$\$;
do \$\$ begin create role anon; exception when duplicate_object then null; end \$\$;
do \$\$ begin create role service_role; exception when duplicate_object then null; end \$\$;
create schema if not exists auth;
create schema if not exists extensions;
create table if not exists auth.users (id uuid primary key default gen_random_uuid());
create or replace function auth.uid() returns uuid language sql stable as \$\$ select null::uuid \$\$;
create or replace function auth.role() returns text language sql stable as \$\$ select 'authenticated'::text \$\$;
create or replace function auth.jwt() returns jsonb language sql stable as \$\$ select '{}'::jsonb \$\$;
alter database ${DB_NAME} set search_path = public, extensions;
SQL
then
    echo "FATAL: could not install the Supabase stubs" >&2
    exit 2
fi

applied=0
for f in $(ls "$ROOT"/db/migrations/*.sql | sort); do
    if docker exec -i "$CID" psql -U postgres -d "$DB_NAME" -v ON_ERROR_STOP=1 -q -f - < "$f" >"$TMP_DIR/mig.err" 2>&1; then
        applied=$((applied + 1))
    else
        echo "FAIL: migration did not apply: $(basename "$f")" >&2
        grep -m3 -i 'error' "$TMP_DIR/mig.err" >&2
        exit 2
    fi
done
echo "[drift] applied $applied migrations"

if ! npm install --silent --no-audit --no-fund --prefix "$TMP_DIR/cli" \
        "supabase@${SUPABASE_CLI_VERSION}" >"$TMP_DIR/npm.err" 2>&1; then
    echo "FATAL: could not install supabase@${SUPABASE_CLI_VERSION}" >&2
    tail -5 "$TMP_DIR/npm.err" >&2
    exit 2
fi
SUPABASE_BIN="$TMP_DIR/cli/node_modules/.bin/supabase"
[ -x "$SUPABASE_BIN" ] || { echo "FATAL: supabase CLI not found after install" >&2; exit 2; }
echo "[drift] cli: $("$SUPABASE_BIN" --version 2>&1 | tr -d '\n')  biome: $("$ROOT/node_modules/.bin/biome" --version)"

# Called directly rather than through `npx`: on a cold cache npx prints its
# install notice on stdout, which lands inside the generated TypeScript.
if ! "$SUPABASE_BIN" gen types typescript \
        --db-url "postgresql://postgres:${DB_PASS}@127.0.0.1:${HOST_PORT}/${DB_NAME}" \
        > "$TMP_DIR/raw.ts" 2>"$TMP_DIR/gen.err"; then
    echo "FATAL: supabase gen types failed" >&2
    tail -5 "$TMP_DIR/gen.err" >&2
    exit 2
fi

if [ ! -s "$TMP_DIR/raw.ts" ] || ! grep -q '^export type Json' "$TMP_DIR/raw.ts"; then
    echo "FATAL: supabase gen types produced unexpected output; first lines:" >&2
    head -3 "$TMP_DIR/raw.ts" >&2
    exit 2
fi

# The CLI prints advisories on stdout — a TLS warning box, and a blank line — so
# keep only the generated TypeScript and drop whatever precedes it. Piping its
# stdout straight into TypeScript is what made biome report a parse error.
sed -n '/^export type Json/,$p' "$TMP_DIR/raw.ts" > "$TMP_DIR/clean.ts"
mv "$TMP_DIR/clean.ts" "$TMP_DIR/raw.ts"

# Format with the repo's own biome so the comparison is about content, not layout.
GENERATED="$TMP_DIR/generated.ts"
cp "$TMP_DIR/raw.ts" "$GENERATED"
"$ROOT/node_modules/.bin/biome" format --write --stdin-file-path=generated.ts \
    < "$GENERATED" > "$TMP_DIR/formatted.ts" 2>"$TMP_DIR/biome.err"
if [ ! -s "$TMP_DIR/formatted.ts" ]; then
    echo "FATAL: biome could not format the generated types" >&2
    head -20 "$TMP_DIR/biome.err" >&2
    echo "--- generated output: $(wc -c < "$TMP_DIR/raw.ts") bytes, first 3 lines ---" >&2
    head -3 "$TMP_DIR/raw.ts" >&2
    echo "--- tail 3 lines ---" >&2
    tail -3 "$TMP_DIR/raw.ts" >&2
    exit 2
fi

if [ "$WRITE" -eq 1 ]; then
    cp "$TMP_DIR/formatted.ts" "$TARGET"
    echo "[drift] wrote $TARGET"
    exit 0
fi

if diff -q "$TARGET" "$TMP_DIR/formatted.ts" >/dev/null; then
    echo "[drift] OK — database-types.ts matches the migrations ($applied migrations replayed)"
    exit 0
fi

echo
echo "FAIL: database-types.ts does not match the schema produced by db/migrations."
echo "      $(diff -u "$TARGET" "$TMP_DIR/formatted.ts" | grep -c '^[+-][^+-]') changed lines; first 30:"
echo
diff -u "$TARGET" "$TMP_DIR/formatted.ts" | head -30
echo
echo "  Regenerate with: scripts/check_types_drift.sh --write"
echo "  A table that exists only in production is not described by the migrations,"
echo "  and an engine-owned one should stay out of the types."
exit 1
