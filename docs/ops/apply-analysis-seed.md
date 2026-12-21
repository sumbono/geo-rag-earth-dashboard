# Applying the land-analysis seed to an EXISTING database

`deploy/initdb/03-seed-analysis.sh` runs only on **first boot of a fresh
`pgdata` volume**. Any database that already exists — including this
machine's live `geo` — never re-runs initdb, so the `analysis_region_year`
table (3675 rows = 147 regions × 25 years, 2002–2026) must be applied
manually once per environment.

## Apply — standard compose (local / fresh environments)

```bash
docker compose exec -T db psql -U postgres -d geo < fixtures/land-analysis/seed.sql
```

## Apply — Coolify stack (geo.sumbono.dev lives here)

```bash
docker compose -f docker-compose.coolify.yml exec -T db psql -U postgres -d geo < fixtures/land-analysis/seed.sql
```

(If the stack is managed by Coolify's own project naming, the equivalent is
`docker exec -i <db-container> psql -U postgres -d geo < fixtures/land-analysis/seed.sql`.)

## Verify

```bash
docker compose exec -T db psql -U postgres -d geo -c \
  "SELECT count(*) FROM analysis_region_year;"   # expect 3675
```

## NEVER `docker compose down -v`

**This machine hosts the live geo.sumbono.dev stack.** `down -v` destroys
the `pgdata` volume — production data is not recoverable from it. There is
no scenario in these docs that calls for `-v`; seed problems are fixed by
re-applying the seed (idempotent), never by recreating the volume.

## Fresh volumes: skipping seeds

On a **fresh** volume the initdb entrypoint applies `02-seed.sh` then
`03-seed-analysis.sh`. Two independent switches (both loud on stderr):

- `SEED_SKIP=1` — **umbrella**: skips ALL seeding (both scripts; the stack
  boots unseeded).
- `SEED_ANALYSIS_SKIP=1` — skips only the analysis seed (02 still applies).

## Idempotence

The seed is `CREATE TABLE IF NOT EXISTS` + `INSERT ... ON CONFLICT
(region_id, year) DO NOTHING` — re-applying is a no-op. This is proven on
every api test run against a fresh dropped-and-recreated database:
`apps/api/tests/test_analysis_seed.py::test_seed_sql_idempotent_on_fresh_throwaway_db`.
