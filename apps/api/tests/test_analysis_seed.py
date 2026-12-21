"""Task 2: analysis_region_year model matches shipped seed.sql, and the
shipped seed applies idempotently onto a fresh throwaway database.

(a) is the DDL-drift gate: the SQLAlchemy model is what init_db's create_all
    builds on an empty volume; the seed is what fills it. If the two disagree
    on columns/types/nullability/PK, fresh boots and seeded boots diverge.
(b) is the throwaway-DB idempotence check the plan asks for: seed twice onto
    a dropped-and-recreated analysis_test (never `geo`), count == 3675 both
    times. Fresh-per-session recreate gives the "empty DB" semantics of a
    throwaway container without docker-in-test (compose db is the suite's
    established pattern — geo_test/land_test).
"""

import re
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import Float, Integer, Text

SEED_SQL = (
    Path(__file__).resolve().parents[3] / "fixtures" / "land-analysis" / "seed.sql"
)
N_ROWS = 3675  # 147 regions x 25 years (2002-2026), shipped manifest contract


def _seed_ddl() -> tuple[list[tuple[str, str, bool]], list[str]]:
    """Parse (columns, pk) out of the shipped seed.sql CREATE TABLE.

    Column tuples are (name, type, nullable) — nullable, NOT notnull, so the
    model side can compare `column.nullable` directly.
    """
    sql = SEED_SQL.read_text()
    m = re.search(
        r"CREATE TABLE IF NOT EXISTS analysis_region_year\s*\((.*?)\)\s*;",
        sql,
        re.DOTALL,
    )
    assert m, "seed.sql must contain CREATE TABLE analysis_region_year"
    cols: list[tuple[str, str, bool]] = []
    pk: list[str] = []
    for line in m.group(1).splitlines():
        line = line.strip().rstrip(",")
        if not line:
            continue
        if line.upper().startswith("PRIMARY KEY"):
            pk = re.findall(r"[a-z_]+", line.split("(", 1)[1])
            continue
        nullable = "NOT NULL" not in line.upper()
        without_notnull = re.sub(r"\s+NOT NULL", "", line, flags=re.IGNORECASE)
        parts = without_notnull.split()
        # multi-word types: "DOUBLE PRECISION" must stay together
        cols.append((parts[0], " ".join(parts[1:]).upper(), nullable))
    return cols, pk


def _sa_pg_type(col) -> str:
    t = col.type
    if isinstance(t, Text):
        return "TEXT"
    if isinstance(t, Integer):
        return "INTEGER"
    if isinstance(t, Float):
        # Postgres FLOAT without precision IS double precision (float8);
        # the shipped seed spells that out as DOUBLE PRECISION.
        return "DOUBLE PRECISION"
    raise AssertionError(f"unexpected column type {t!r} — extend the map consciously")


def test_model_matches_shipped_seed_ddl():
    from app.models import (
        AnalysisRegionYear,
    )

    seed_cols, seed_pk = _seed_ddl()
    # exactly one table in the seed: no second table to drift against
    assert SEED_SQL.read_text().count("CREATE TABLE") == 1

    tbl = AnalysisRegionYear.__table__
    # (name, pg-type, nullable); SQLAlchemy sets nullable=False on PK columns,
    # matching the seed's NOT NULL on region_id/year.
    sa_norm = [(c.name, _sa_pg_type(c), c.nullable) for c in tbl.columns]
    assert sa_norm == seed_cols, (
        f"model drifted from seed.sql:\n  model:  {sa_norm}\n  seed:   {seed_cols}"
    )
    model_pk = set(tbl.primary_key.columns.keys())
    assert model_pk == set(seed_pk), (
        f"PK mismatch: model {sorted(model_pk)} vs seed {sorted(seed_pk)}"
    )
    assert tbl.name == "analysis_region_year"


@pytest.mark.db  # needs compose db — deselect locally with "-m 'not db'"
def test_seed_sql_idempotent_on_fresh_throwaway_db():
    admin = "postgresql://postgres:postgres@localhost:5432/postgres"
    dsn = "postgresql://postgres:postgres@localhost:5432/analysis_test"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS analysis_test")
        conn.execute("CREATE DATABASE analysis_test")

    sql = SEED_SQL.read_text()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(sql)  # first apply: CREATE TABLE + 3675 inserts
        first = conn.execute(
            "SELECT count(*) FROM analysis_region_year"
        ).fetchone()[0]
        conn.execute(sql)  # second apply: ON CONFLICT DO NOTHING, no-op
        second = conn.execute(
            "SELECT count(*) FROM analysis_region_year"
        ).fetchone()[0]

    assert first == N_ROWS, f"first apply gave {first}, expected {N_ROWS}"
    assert second == N_ROWS, f"second apply changed the count to {second}"
