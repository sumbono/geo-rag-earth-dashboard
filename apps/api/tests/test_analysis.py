"""Task 3: file-backed /analysis/meta + /analysis/regions endpoints.

Honesty contract: meta serves the shipped manifest verbatim (parsed equality
— every key, every value); regions serves the shipped FeatureCollection.
Missing fixtures degrade to 404 with an honest detail, never a 500.
"""

import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "land-analysis"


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


def test_openapi_gains_exactly_two_analysis_paths(create_client):
    paths = create_client.get("/openapi.json").json()["paths"]
    assert len(paths) == 14, f"expected 12 baseline + 2 analysis, got {len(paths)}"
    assert "/analysis/meta" in paths
    assert "/analysis/regions" in paths
