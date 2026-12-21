import json
from pathlib import Path

import pandas as pd
import psycopg
import pytest
from conftest import (
    TEST_DISPLAY_PX,
    TESTS_FIXTURES,
    YEARS_25,
    _register_local,
    make_display_buffers,
)
from land_pipeline.config import PipelineConfig
from land_pipeline.discover import run_discover
from land_pipeline.frames import run_frames
from land_pipeline.package import run_package
from psycopg import errors as pg_errors

N_REGIONS = 3  # governorates_tiny.geojson


def _run(dsn: str, sql: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(sql)


def _query(dsn: str, sql: str) -> list:
    with psycopg.connect(dsn) as conn:
        return [row[0] for row in conn.execute(sql).fetchall()]


@pytest.fixture(scope="session")
def pg_url():
    """Dedicated land_test DB — never touches `geo` (api conftest pattern)."""
    admin = "postgresql://postgres:postgres@localhost:5432/postgres"
    try:
        _run(admin, "CREATE DATABASE land_test")
    except pg_errors.DuplicateDatabase:
        pass
    yield "postgresql://postgres:postgres@localhost:5432/land_test"


@pytest.fixture
def package_out(tmp_path, mock_local_stac):
    cfg = PipelineConfig(
        aoi_bbox=(46.6, 24.6, 46.9, 24.9),
        years=YEARS_25,
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
        display_px=TEST_DISPLAY_PX,
        catalog_url="https://fixture.local/stac/v1",
        boundaries_path=TESTS_FIXTURES / "governorates_tiny.geojson",
    )
    make_display_buffers(cfg)
    _register_local(mock_local_stac, cfg.catalog_url)
    run_discover(cfg)   # items_manifest → manifest.sensors (real platforms)

    # synthetic zonal_final: 3 regions × 25 years, trend 0.12 °C/yr,
    # R3 has zero green counts → green_mean NULL in seed
    rows = []
    for rid, name, base in (("R1", "Left half", 35.0),
                            ("R2", "Right half", 30.0),
                            ("R3", "Center overlap", 40.0)):
        for i, year in enumerate(cfg.years):
            mean = base + 0.12 * i
            rows.append({
                "region_id": rid, "region_name": name, "year": year,
                "sum_c": mean * 100, "count_c": 100,
                "sum_built_c": (mean + 3) * 40, "count_built_c": 40,
                "sum_green_c": 0.0,
                "count_green_c": 0 if rid == "R3" else 40,
                "sum_ndvi": 0.5, "count_ndvi": 100,
                "mean_c": mean,
                "built_mean_c": mean + 3,
                "green_mean_c": float("nan") if rid == "R3" else mean - 2,
            })
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(cfg.out_dir / "zonal_final.csv", index=False)
    run_frames(cfg)
    run_package(cfg)
    return cfg.fixtures_dir


def test_manifest_schema_and_no_hardcoded_date(package_out):
    m = json.loads((package_out / "manifest.json").read_text())
    assert set(m) >= {"product", "years", "generated_at", "color_scale",
                      "frame_bounds", "attribution", "not_used", "checksums",
                      "selection_method", "known_limitations"}
    assert m["years"] == list(range(2002, 2027))
    assert m["not_used"] == "Google Earth Engine"
    # Plan 2 Task 11: honest resolution fields (source_resolution_m +
    # frame_size_px replace the misleading resolution_m) and the GHSL
    # attribution licensing ruling (user, 2026-12-20).
    assert "resolution_m" not in m, "renamed to source_resolution_m"
    assert m["source_resolution_m"] == 30
    assert isinstance(m["frame_size_px"], list) and len(m["frame_size_px"]) == 2
    assert all(isinstance(v, int) and v > 0 for v in m["frame_size_px"])
    assert "CC BY-SA 2.0" in m["attribution"]
    assert "GHSL: JRC (CC BY 4.0)" in m["attribution"]
    assert isinstance(m["known_limitations"], list) and len(m["known_limitations"]) >= 4
    assert "composite" in m["selection_method"]   # metric named honestly
    w, s, e, n = m["frame_bounds"]
    assert w < e and s < n                          # valid lon/lat corners
    # generated_at must be fresh (no hardcoded date): matches this test run
    assert m["generated_at"][:4] >= "2026"


@pytest.mark.db   # needs compose db — deselect locally with "-m 'not db'"
def test_seed_sql_is_idempotent_and_complete(package_out, pg_url):
    sql = (package_out / "seed.sql").read_text()
    _run(pg_url, sql)
    _run(pg_url, sql)          # second run: no errors
    rows = _query(pg_url, "SELECT count(*) FROM analysis_region_year")
    assert rows[0] == N_REGIONS * 25
    rates = _query(pg_url, "SELECT warming_rate_c_per_yr FROM analysis_region_year")
    assert all(r is not None for r in rates)
    null_green = _query(
        pg_url,
        "SELECT count(*) FROM analysis_region_year "
        "WHERE region_id = 'R3' AND green_mean_c IS NULL",
    )
    assert null_green[0] == 25  # zero-count green stays NULL, not 0


def test_regions_geojson_simplifies_within_budget(package_out):
    gj = json.loads((package_out / "regions.geojson").read_text())
    assert len(gj["features"]) == N_REGIONS
    assert (package_out / "regions.geojson").stat().st_size < 2_000_000


def test_shipped_artifacts_meet_budget_and_carry_stats():
    """Regression guard for the SHIPPED product (not the synthetic fixture):
    the plan's own2MB geojson budget (missed once in production) and the
    spec's 'stats attached' requirement (review Important #2/#3)."""
    shipped = Path(__file__).resolve().parents[2] / "fixtures" / "land-analysis"
    regions_path = shipped / "regions.geojson"
    assert regions_path.exists(), "shipped fixtures missing"
    assert regions_path.stat().st_size < 2_000_000
    gj = json.loads(regions_path.read_text())
    props = gj["features"][0]["properties"]
    assert {"mean_c", "warming_rate_c_per_yr", "null_years",
            "stats_year"} <= set(props)


def test_shipped_manifest_checksums_and_honesty_fields():
    """Plan 2 Task 11: every shipped checksum verifies, and the shipped
    manifest carries the honest resolution fields + GHSL attribution ruling.

    Red against the stale pre-regeneration manifest (resolution_m, no GHSL),
    green after `--stage package` rewrites fixtures from the display buffers.
    """
    import hashlib

    shipped = Path(__file__).resolve().parents[2] / "fixtures" / "land-analysis"
    m = json.loads((shipped / "manifest.json").read_text())

    # honesty/licensing fields (user rulings, 2026-12-20)
    assert "resolution_m" not in m, "stale manifest: renamed to source_resolution_m"
    assert m["source_resolution_m"] == 30
    assert isinstance(m["frame_size_px"], list) and len(m["frame_size_px"]) == 2
    assert "GHSL: JRC (CC BY 4.0)" in m["attribution"]

    # the deferred minor: every checksum entry matches the shipped bytes
    assert m["checksums"], "manifest must checksum its shipped files"
    for rel, expected in sorted(m["checksums"].items()):
        path = shipped / rel
        assert path.is_file(), f"checksummed file missing: {rel}"
        digest = f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        assert digest == expected, f"checksum mismatch: {rel}"
