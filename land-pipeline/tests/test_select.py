import json
from datetime import datetime

import pytest
from land_pipeline.config import PipelineConfig
from land_pipeline.errors import NoScenesError
from land_pipeline.select import run_select

TILE = "p013r045"
# JJA trio, already in the cloud order they must appear in after sorting.
JJA_SCENE_IDS = ["L7_jja_c5", "L7_jja_c12", "L7_jja_c20"]


def _item(item_id: str, month: int, cloud: float) -> dict:
    return {
        "id": item_id,
        "datetime": f"2010-{month:02d}-10T05:00:00Z",
        "platform": "landsat-7",
        "tile_id": TILE,
        "path": 13,
        "row": 45,
        "cloud_cover": cloud,
        "assets": {"red": "r.tif", "nir08": "n.tif",
                   "lwir": "t.tif", "qa_pixel": "q.tif"},
    }


def _write_manifest(out_dir, items: list[dict]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "items_manifest.json").write_text(json.dumps(
        {"generated_at": "2026-12-12T00:00:00+00:00",
         "catalog": "planetarycomputer",
         "collections": ["landsat-c2-l2"],
         "items": items},
    ))


@pytest.fixture
def select_fixture(tmp_path):
    """8 scenes for one tile-year: 3 in JJA (clouds 5/12/20), 5 outside."""
    items = [
        _item("L7_jja_c5", 7, 5.0),
        _item("L7_jja_c12", 6, 12.0),
        _item("L7_jja_c20", 8, 20.0),
        _item("L7_winter_c8", 1, 8.0),
        _item("L7_spring_c15", 4, 15.0),
        _item("L7_autumn_c30", 10, 30.0),
        _item("L7_spring_c40", 3, 40.0),
        _item("L7_winter_c55", 2, 55.0),
    ]
    # expected JJA-first order by cloud among JJA months
    jja = [i for i in items if datetime.strptime(i["datetime"], "%Y-%m-%dT%H:%M:%SZ").month in (6, 7, 8)]
    jja.sort(key=lambda i: i["cloud_cover"])
    assert [i["id"] for i in jja] == JJA_SCENE_IDS  # fixture self-check
    _write_manifest(tmp_path / "out", items)
    return PipelineConfig(
        aoi_bbox=(10.0, -10.0, 11.0, -9.0),
        years=(2010,),
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
    )


@pytest.fixture
def cfg_empty_year(tmp_path):
    """Manifest with 2010 scenes only; config also requests 2011 (empty)."""
    items = [_item("L7_2010_c10", 7, 10.0)]
    _write_manifest(tmp_path / "out", items)
    return PipelineConfig(
        aoi_bbox=(10.0, -10.0, 11.0, -9.0),
        years=(2010, 2011),
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
    )


def test_select_prefers_dry_season_and_caps_count(select_fixture):
    cfg = select_fixture
    data = json.loads(run_select(cfg).read_text())
    entry = data["tile_years"][TILE]["2010"]
    assert len(entry["scenes"]) <= cfg.max_scenes_per_tile_year      # cap = 6
    assert entry["scenes"][:3] == JJA_SCENE_IDS                      # JJA first


def test_select_raises_when_year_has_no_scenes(cfg_empty_year):
    with pytest.raises(NoScenesError) as ei:
        run_select(cfg_empty_year)
    assert ei.value.args[1] in ("2011",) or isinstance(ei.value.args[0], int)


def test_select_skips_scenes_without_thermal_band(select_fixture):
    # Real-run preflight found 20 L2SR products (SR-only, no lwir/lwir11)
    # in the manifest — they cannot contribute LST and must not enter the
    # shortlist (one crashed accumulate with KeyError: 'lwir').
    cfg = select_fixture
    manifest_path = cfg.out_dir / "items_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["items"].append({
        "id": "LT05_L2SR_158049_20020807_02_T2",
        "datetime": "2010-07-15T05:00:00Z",
        "platform": "landsat-5",
        "tile_id": TILE,
        "path": 13,
        "row": 45,
        "cloud_cover": 1.0,          # tempting: lowest cloud of all
        "assets": {"red": "r.tif", "qa_pixel": "q.tif"},  # NO thermal
    })
    manifest_path.write_text(json.dumps(manifest))

    data = json.loads(run_select(cfg).read_text())
    scenes = data["tile_years"][TILE]["2010"]["scenes"]
    assert "LT05_L2SR_158049_20020807_02_T2" not in scenes
