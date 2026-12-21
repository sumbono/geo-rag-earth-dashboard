#!/bin/sh
# Plan 2 Task 2 — apply the land-analysis seed on first DB boot, alphabetically
# AFTER 02-seed.sh in /docker-entrypoint-initdb.d (both scripts share the
# bootstrap server the postgres entrypoint already started: trust auth, direct
# psql, no pg_isready wait — verified against 02-seed.sh on origin/main).
#
# The seed is plain SQL (no gzip gate needed) and idempotent by construction:
# CREATE TABLE IF NOT EXISTS + INSERT ... ON CONFLICT (region_id, year)
# DO NOTHING. Double-apply is safe — apps/api/tests/test_analysis_seed.py
# proves it against a fresh dropped-and-recreated database every run.
#
# EXISTING volumes never re-run initdb: apply manually per
# docs/ops/apply-analysis-seed.md. NEVER `docker compose down -v` on this
# machine — it hosts the live geo.sumbono.dev stack; -v destroys pgdata.
#
# Must be EXECUTABLE (same reason as 02: the entrypoint executes *.sh and
# *sources* non-executable ones; a sourced `exit` would kill the entrypoint).
#
# Env overrides:
#   SEED_DB             target database (default $POSTGRES_DB, i.e. geo)
#   SEED_SQL            path to the seed (default /fixtures/land-analysis/seed.sql,
#                       via the ./fixtures bind mount shared with 02)
#   SEED_SKIP           =1 → umbrella skip shared with 02-seed.sh: boot with
#                       NO seeding at all (deferred minor #6 — one switch to
#                       reason about "skip all seeding")
#   SEED_ANALYSIS_SKIP  =1 → skip ONLY the analysis seed (02 still applies)
set -eu

SEED_DB="${SEED_DB:-${POSTGRES_DB:-geo}}"
SEED_SQL="${SEED_SQL:-/fixtures/land-analysis/seed.sql}"

if [ "${SEED_SKIP:-}" = "1" ]; then
  echo "03-seed-analysis: SEED_SKIP=1 — skipping land-analysis seed (umbrella switch with 02-seed; table stays absent)" >&2
  exit 0
fi

if [ "${SEED_ANALYSIS_SKIP:-}" = "1" ]; then
  echo "03-seed-analysis: SEED_ANALYSIS_SKIP=1 — skipping land-analysis seed (table stays absent)" >&2
  exit 0
fi

if [ ! -f "$SEED_SQL" ]; then
  echo "03-seed-analysis: ERROR: seed '$SEED_SQL' not found — refusing to boot without analysis_region_year (restore the fixtures mount, or set SEED_SKIP=1 / SEED_ANALYSIS_SKIP=1 to skip deliberately)" >&2
  exit 1
fi

psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d "$SEED_DB" -f "$SEED_SQL"

echo "03-seed-analysis: applied $SEED_SQL into $SEED_DB"
