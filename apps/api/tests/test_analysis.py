"""Task 3+4: file-backed /analysis/meta + /analysis/regions, SQL-backed
/analysis/series + /analysis/ranking.

Honesty contract: meta serves the shipped manifest verbatim (parsed equality
— every key, every value); regions serves the shipped FeatureCollection.
Missing fixtures degrade to 404 with an honest detail, never a 500.
"""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "land-analysis"
AR_RAYTH = "3984122B90940708913135"  # shipped regions.geojson id, 25 points
FIVE_METRICS = (
    "mean_c",
    "anomaly_c",
    "warming_rate_c_per_yr",
    "built_mean_c",
    "green_mean_c",
)


@pytest.fixture(scope="session")
def analysis_seeded():
    """Apply the shipped seed.sql to the suite DB (geo_test) once per session.

    Same dedicated-DB discipline as the rest of the suite: never `geo`,
    never prod. The seed is idempotent (ON CONFLICT), so re-seeding an
    analysis_region_year left behind by a previous run is a no-op.
    """
    import psycopg
    from app.config import Settings

    dsn = Settings().database_url.replace("+psycopg", "")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute((FIXTURES / "seed.sql").read_text())
    yield


def test_meta_verbatim_with_honesty_fields(create_client):
    r = create_client.get("/analysis/meta")
    assert r.status_code == 200
    expected = json.loads((FIXTURES / "manifest.json").read_text())
    assert r.json() == expected, "meta must be the shipped manifest, verbatim"
    data = r.json()
    assert len(data["known_limitations"]) >= 4
    assert data["not_used"] == "Google Earth Engine"


def test_regions_feature_collection(create_client):
    r = create_client.get("/analysis/regions")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/geo+json")
    expected = json.loads((FIXTURES / "regions.geojson").read_text())
    assert r.json() == expected, "regions must be the shipped GeoJSON, verbatim"
    data = r.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 147
    props = data["features"][0]["properties"]
    assert "mean_c" in props
    assert "warming_rate_c_per_yr" in props


def test_missing_fixtures_404_not_500(create_client, tmp_path):
    """Empty analysis_dir → honest 404 on both endpoints (never a crash)."""
    settings = create_client.app.state.settings
    original = settings.analysis_dir
    settings.analysis_dir = str(tmp_path)  # empty temp dir
    try:
        meta = create_client.get("/analysis/meta")
        regions = create_client.get("/analysis/regions")
    finally:
        settings.analysis_dir = original
    assert meta.status_code == 404
    assert meta.json()["detail"] == "analysis fixtures not installed"
    assert regions.status_code == 404
    assert regions.json()["detail"] == "analysis fixtures not installed"


def test_openapi_analysis_paths_exact(create_client):
    """12-path baseline + exactly the /analysis endpoints this plan adds.

    The expected set grows one entry per router task (T3: meta+regions,
    T4: series+ranking, T5: frames → 17, matching check-live's gate).
    """
    paths = create_client.get("/openapi.json").json()["paths"]
    analysis_paths = sorted(p for p in paths if p.startswith("/analysis/"))
    assert analysis_paths == [
        "/analysis/frames",
        "/analysis/meta",
        "/analysis/ranking",
        "/analysis/regions",
        "/analysis/series",
    ]
    assert len(paths) == 12 + len(analysis_paths)


# ── Task 4: series + ranking (SQL) ──────────────────────────────────────────


def test_series_ar_rayth_25_points_one_null_2012(create_client, analysis_seeded):
    r = create_client.get("/analysis/series", params={"region_id": AR_RAYTH})
    assert r.status_code == 200
    data = r.json()
    assert data["region_id"] == AR_RAYTH
    assert data["region_name"] == "Ar Rayth"
    points = data["points"]
    assert len(points) == 25
    years = [p["year"] for p in points]
    assert years == sorted(years), "points must be ordered by year"
    assert years == list(range(2002, 2027))
    assert set(points[0]) == {"year", "mean_c", "anomaly_c", "warming_rate_c_per_yr"}
    nulls = [p for p in points if p["mean_c"] is None]
    assert len(nulls) == 1, f"Ar Rayth must have exactly one null mean_c, got {len(nulls)}"
    assert nulls[0]["year"] == 2012


def test_series_unknown_region_404(create_client, analysis_seeded):
    r = create_client.get("/analysis/series", params={"region_id": "no-such-region"})
    assert r.status_code == 404


def test_series_missing_param_422(create_client, analysis_seeded):
    assert create_client.get("/analysis/series").status_code == 422


def test_ranking_mean_c_desc_nulls_last(create_client, analysis_seeded):
    r = create_client.get(
        "/analysis/ranking", params={"year": 2026, "metric": "mean_c"}
    )
    assert r.status_code == 200
    data = r.json()
    assert data["year"] == 2026
    assert data["metric"] == "mean_c"
    rows = data["rows"]
    assert len(rows) == 147
    assert set(rows[0]) == {"region_id", "region_name", "value"}
    values = [row["value"] for row in rows]
    non_null = [v for v in values if v is not None]
    assert non_null == sorted(non_null, reverse=True), "values must be DESC"
    if None in values:
        first_null = values.index(None)
        assert all(v is None for v in values[first_null:]), "NULLs must be last"


def test_ranking_accepts_all_five_allowlisted_metrics(create_client, analysis_seeded):
    for metric in FIVE_METRICS:
        r = create_client.get(
            "/analysis/ranking", params={"year": 2010, "metric": metric}
        )
        assert r.status_code == 200, f"{metric}: {r.status_code} {r.text}"
        body = r.json()
        assert body["metric"] == metric
        assert len(body["rows"]) == 147


def test_ranking_year_out_of_range_400(create_client, analysis_seeded):
    for year in (2001, 2027, 1999):
        r = create_client.get(
            "/analysis/ranking", params={"year": year, "metric": "mean_c"}
        )
        assert r.status_code == 400, f"year {year} must be 400"


def test_ranking_unknown_metric_400_blocks_injection(create_client, analysis_seeded):
    for bad in ("temperature", "1;DROP TABLE analysis_region_year", "mean_c; --", ""):
        r = create_client.get(
            "/analysis/ranking", params={"year": 2026, "metric": bad}
        )
        assert r.status_code == 400, f"metric {bad!r} must be 400"
    # the injection attempt must not have damaged the table
    ok = create_client.get(
        "/analysis/ranking", params={"year": 2026, "metric": "mean_c"}
    )
    assert ok.status_code == 200 and len(ok.json()["rows"]) == 147


def test_ranking_missing_params_422(create_client, analysis_seeded):
    assert create_client.get("/analysis/ranking").status_code == 422
    assert (
        create_client.get("/analysis/ranking", params={"year": 2026}).status_code
        == 422
    )
    assert (
        create_client.get(
            "/analysis/ranking", params={"metric": "mean_c"}
        ).status_code
        == 422
    )


# ── Task 5: frames endpoint ─────────────────────────────────────────────────


def test_frames_from_manifest_with_api_prefixed_urls(create_client):
    r = create_client.get("/analysis/frames")
    assert r.status_code == 200
    data = r.json()
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    frames = data["frames"]
    assert len(frames) == 25
    assert [f["year"] for f in frames] == manifest["years"], "years from manifest"
    for f in frames:
        assert set(f) == {"year", "url"}
        # Finding 1: only /api/* is proxied — clients use these verbatim
        assert f["url"] == f"/api/analysis-assets/frames/frame_{f['year']}.webp"
    assert data["animation_url"] == (
        "/api/analysis-assets/animation/land_analysis_ksa.mp4"
    )
    # frame_bounds deliberately NOT here — single source of truth is /meta
    assert "frame_bounds" not in data


def test_frames_404_without_fixtures(create_client, tmp_path):
    settings = create_client.app.state.settings
    original = settings.analysis_dir
    settings.analysis_dir = str(tmp_path)
    try:
        r = create_client.get("/analysis/frames")
    finally:
        settings.analysis_dir = original
    assert r.status_code == 404
    assert r.json()["detail"] == "analysis fixtures not installed"


# ── Task 12 final-review fix pass: plan-mandated per-route rate limit ───────


@pytest.mark.parametrize(
    "path",
    [
        "/analysis/meta",
        "/analysis/regions",
        "/analysis/ranking?year=2026&metric=mean_c",
        "/analysis/series?region_id=3984122B90940708913135",
        "/analysis/frames",
    ],
)
def test_analysis_endpoints_rate_limited(limited_client, analysis_seeded, path):
    """Plan Global Constraint: 300/min per analysis endpoint — the backstop
    under the client's scrubber-debounce contract (every other data router
    attaches @limiter.limit; this one must too)."""
    for i in range(300):
        r = limited_client.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code} at request {i + 1}"
    assert limited_client.get(path).status_code == 429, f"{path} not limited at 301"
