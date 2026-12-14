import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from conftest import TESTS_FIXTURES
from land_pipeline.accumulate import _signed, qa_mask, run_accumulate, scale_st_dn


def test_st_dn_scales_to_kelvin():
    # fixture COG stores lwir11 DN = 15000 → K = 15000*0.00341802 + 149.0
    assert scale_st_dn(np.array([15000]))[0] == pytest.approx(200.2703, abs=1e-3)


def test_qa_pixel_clouds_excluded(golden_scene):
    # fixture qa_pixel: bit 3 (cloud) set on a known 10×10 block; the real
    # L5 window additionally carries fill (bit 0, DN=0 → −124 °C) in the
    # bottom-right corner — the mask must exclude BOTH (brief's literal
    # `mask[10:,10:].all()` cannot hold on an honest real scene; ruling in
    # ledger).
    mask = qa_mask(golden_scene.qa)          # True = valid (L8)
    assert not mask[0:10, 0:10].any()        # injected cloudy block excluded
    assert mask[10:430, 10:490].all()        # clear interior all valid
    # fill (bit0) exclusion — proven on the L5 fixture, which really has fill:
    mask5 = qa_mask(golden_scene.qa_l5)
    fill5 = (golden_scene.qa_l5.astype(np.uint16) & 1) == 1
    assert fill5.any()                       # fixture still carries real fill
    assert not mask5[fill5].any()            # every fill pixel excluded


def test_lst_desert_range_is_plausible(golden_scene, ksa_cfg_tiny):
    run_accumulate(ksa_cfg_tiny)
    table = pd.read_csv(ksa_cfg_tiny.out_dir / "analysis_table.csv")
    means = table.sum_c / table.count_c
    assert means.between(0, 85).all()  # sanity band wide enough for real
    # desert data: Arabian midday surface temps can exceed 70 °C, and the
    # fixture may be summer-biased — a tight bound fails on TRUE data
    assert table.count_c.gt(0).all()         # never NaN/zero-count rows


def test_signed_delegates_all_http_urls(monkeypatch):
    # Regression: the old condition required "planetarycomputer" in the URL,
    # but PC assets live on *.blob.core.windows.net — real runs opened
    # UNSIGNED private blobs and died with Azure 409 (Task 9 preflight).
    calls = []
    fake_sign = lambda u: (calls.append(u), u + "?sig=fake")[1]
    monkeypatch.setattr("land_pipeline.accumulate.planetary_computer.sign",
                        fake_sign)
    azure = ("https://landsateuwest.blob.core.windows.net/landsat-c2/"
             "x_QA_PIXEL.TIF")
    out = _signed(azure)
    assert calls == [azure]                     # sign() WAS invoked
    assert out == azure + "?sig=fake"           # signed result used
    assert _signed("tests/fixtures/x.tif") == "tests/fixtures/x.tif"  # local


def test_clip_regions_bounds_stay_inside_window():
    """The memory-cap invariant: clipped geometry bounds must stay inside
    the pixel window — that is what stops rasterstats' boundless_array
    from allocating feature-bbox-sized (multi-GB) arrays per region."""
    from land_pipeline.accumulate import _clip_regions_for_window
    from rasterio.transform import from_origin
    from shapely.geometry import box as sbox

    regions = gpd.GeoDataFrame(
        {"region_id": ["inside", "far_away", "partial"]},
        geometry=[
            sbox(1, 1, 5, 5),            # fully inside the 10x10 window
            sbox(1000, 1000, 2000, 2000),  # nowhere near it
            sbox(8, 8, 50, 50),           # straddles the window edge
        ],
        crs="EPSG:3857",
    )
    transform = from_origin(0, 10, 1, 1)  # 10x10 window covering [0,10]²
    sub, positions = _clip_regions_for_window(regions, transform, 10, 10)
    assert list(sub["region_id"]) == ["inside", "partial"]
    assert positions == [0, 2]
    w, s, e, n = sub.total_bounds
    assert w >= -1 and s >= -1 and e <= 11 and n <= 11  # inside ±1px rounding
    # the far-away region contributes nothing (positions exclude it)
    assert 1 not in positions


def test_clip_regions_empty_window_returns_nothing():
    """A window over sea/neighbourhood (no KSA governorate) must yield an
    empty subset — compute_tile_year skips zonal there (rasterstats raises
    on zero features; the production crash this guards)."""
    from land_pipeline.accumulate import _clip_regions_for_window
    from rasterio.transform import from_origin
    from shapely.geometry import box as sbox

    regions = gpd.GeoDataFrame(
        {"region_id": ["a"]}, geometry=[sbox(1, 1, 5, 5)], crs="EPSG:3857")
    sub, positions = _clip_regions_for_window(
        regions, from_origin(500, 510, 1, 1), 10, 10)
    assert len(sub) == 0 and positions == []


def _fixture_item(tmp_path, red_href):
    base = TESTS_FIXTURES
    return {
        "id": "TEST_CORRUPT", "platform": "landsat-8",
        "datetime": "2022-06-30T05:00:00Z",
        "assets": {
            "qa_pixel": str(base / "scene_l8_qa_pixel.tif"),
            "red": red_href,
            "nir08": str(base / "scene_l8_nir08.tif"),
            "lwir11": str(base / "scene_l8_lwir11.tif"),
        },
    }


def test_scene_usable_rejects_non_tiff(tmp_path):
    """Upstream mirror serves HTML payloads with TIFF headers for some
    blobs (verified: LE07 162038 SR_B3) — the detector must exclude them."""
    from land_pipeline.accumulate import _scene_usable
    html = tmp_path / "not_a_tif.html"
    html.write_text("<!DOCTYPE html><html></html>")
    ok, err = _scene_usable(_fixture_item(tmp_path, str(html)))
    assert not ok and err


def test_scene_usable_accepts_fixture_scene(tmp_path):
    from land_pipeline.accumulate import _scene_usable
    ok, err = _scene_usable(_fixture_item(
        tmp_path, str(TESTS_FIXTURES / "scene_l8_red.tif")))
    assert ok, err


def test_compute_raises_when_all_scenes_corrupt(ksa_cfg_tiny, tmp_path):
    from land_pipeline.accumulate import compute_tile_year
    html = tmp_path / "x.html"
    html.write_text("<html></html>")
    corrupt = _fixture_item(tmp_path, str(html))
    with pytest.raises(RuntimeError, match="no usable scenes"):
        compute_tile_year(ksa_cfg_tiny, [corrupt], {})
