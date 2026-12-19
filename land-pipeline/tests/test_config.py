from pathlib import Path

from land_pipeline.config import load_config
from land_pipeline.errors import NoScenesError


def test_default_config_loads_ksa_defaults():
    cfg = load_config(Path("config/ksa-default.json"))
    assert cfg.years == tuple(range(2002, 2027))
    assert cfg.aoi_bbox[0] < cfg.aoi_bbox[2]          # w < e
    assert cfg.cloud_cover_max == 60.0
    assert cfg.baseline_years == (2002, 2010)


def test_no_scenes_error_carries_year_and_tile():
    err = NoScenesError(2011, "p013r045")
    assert err.args == (2011, "p013r045")
