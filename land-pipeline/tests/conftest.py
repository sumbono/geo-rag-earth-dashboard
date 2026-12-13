"""Shared fixtures for land-pipeline tests (grows with each task)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import rasterio
import responses
from land_pipeline.config import PipelineConfig
from land_pipeline.discover import run_discover
from land_pipeline.select import run_select
from stac_fixtures import FIXTURES_DIR, fc_body, register_search

# Scene windows, governorates, built mask and meta live in tests/fixtures/;
# FIXTURES_DIR (stac_fixtures) points at its local_catalog/ subdir.
TESTS_FIXTURES = Path(__file__).parent / "fixtures"


def _local_items() -> list[dict]:
    items: list[dict] = []
    for name in ("items_l8.json", "items_l5.json"):
        items.extend(json.loads((FIXTURES_DIR / name).read_text())["features"])
    return items


@pytest.fixture
def ksa_cfg(tmp_path: Path) -> PipelineConfig:
    """Tiny config: one year, isolated out/fixtures dirs under tmp_path."""
    return PipelineConfig(
        aoi_bbox=(46.5, 24.6, 46.9, 24.9),
        years=(2010,),
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
        workers=1,  # deterministic single-process in tests
    )


@pytest.fixture
def mock_local_stac():
    """Started responses mock serving the committed local catalog (offline)."""
    mock = responses.RequestsMock(assert_all_requests_are_fired=False)
    mock.start()
    try:
        yield mock
    finally:
        mock.stop()


def _register_local(mock, base: str) -> None:
    items = _local_items()

    def responder(request):
        body = fc_body({"type": "FeatureCollection",
                        "features": items, "links": []})
        return (200, {"Content-Type": "application/json"}, body)

    register_search(mock, base, responder)


@pytest.fixture
def ksa_cfg_local(tmp_path: Path, mock_local_stac):
    """Config pointed at a mock STAC endpoint serving the committed local catalog.

    pystac-client cannot open a local directory as a STAC API, so fixture
    items are served through the mocked HTTP layer with asset hrefs pointing
    at committed COGs.
    """
    cfg = PipelineConfig(
        aoi_bbox=(46.0, 24.0, 47.0, 25.0),
        years=(2010, 2020, 2021),
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
        catalog_url="https://fixture.local/stac/v1",
    )
    _register_local(mock_local_stac, cfg.catalog_url)
    return cfg


@pytest.fixture
def ksa_cfg_tiny(tmp_path: Path, mock_local_stac) -> PipelineConfig:
    """Golden-test config: real fixture scenes, complete tile×year matrix,
    committed boundaries + built mask — zero network (CI gate)."""
    meta = json.loads((TESTS_FIXTURES / "fixture_meta.json").read_text())
    cfg = PipelineConfig(
        aoi_bbox=tuple(meta["aoi_bbox_wgs84"]),
        years=tuple(meta["years"]),  # (2002, 2020, 2021)
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
        catalog_url="https://fixture.local/stac/v1",
        boundaries_path=TESTS_FIXTURES / "governorates_tiny.geojson",
        built_mask_path=TESTS_FIXTURES / "built_mask_tiny.tif",
        workers=1,  # deterministic single-process in tests
    )
    _register_local(mock_local_stac, cfg.catalog_url)
    run_discover(cfg)
    run_select(cfg)
    return cfg


@pytest.fixture
def golden_scene() -> SimpleNamespace:
    """The committed scene windows' bands as arrays (L8 + L5 QA)."""

    def read(name: str):
        with rasterio.open(TESTS_FIXTURES / name) as src:
            return src.read(1)

    return SimpleNamespace(
        qa=read("scene_l8_qa_pixel.tif"),
        qa_l5=read("scene_l5_qa_pixel.tif"),
        red=read("scene_l8_red.tif"),
        nir08=read("scene_l8_nir08.tif"),
        lwir11=read("scene_l8_lwir11.tif"),
    )


# --- Task 6: frames fixtures ----------------------------------------------
YEARS_25 = tuple(range(2002, 2027))          # full study period, 25 frames
PLANTED_XY = (10, 12)                        # (row, col) planted 25.0 °C pixel
TEST_DISPLAY_PX = 64                         # tiny grids keep tests fast


def make_display_buffers(cfg: PipelineConfig) -> None:
    """Synthetic out/display/<year>.npy for every cfg.years entry.

    Deterministic gradient 10–40 °C plus one planted 25.0 °C pixel at
    PLANTED_XY in EVERY year — the cross-frame color-identity test depends
    on the planted value never changing.
    """
    import numpy as np
    from land_pipeline.grid import display_grid

    grid = display_grid(cfg)
    display_dir = cfg.out_dir / "display"
    display_dir.mkdir(parents=True, exist_ok=True)
    base = np.linspace(10.0, 40.0, grid.height * grid.width,
                       dtype=np.float32).reshape(grid.height, grid.width)
    for year in cfg.years:
        buf = base.copy()
        buf[PLANTED_XY] = 25.0
        np.save(display_dir / f"{year}.npy", buf)


@pytest.fixture
def frames_cfg(tmp_path: Path) -> PipelineConfig:
    cfg = PipelineConfig(
        aoi_bbox=(46.6, 24.6, 46.9, 24.9),
        years=YEARS_25,
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
        display_px=TEST_DISPLAY_PX,
    )
    make_display_buffers(cfg)
    return cfg


@pytest.fixture
def color_scale(frames_cfg) -> dict:
    """Independently recomputed expected pooled p2–p98 of the synthetic buffers."""
    import numpy as np

    pooled = np.concatenate([
        np.load(frames_cfg.out_dir / "display" / f"{y}.npy").ravel()
        for y in frames_cfg.years
    ])
    pooled = pooled[np.isfinite(pooled)]
    return {
        "unit": "°C",
        "vmin": float(np.percentile(pooled, 2)),
        "vmax": float(np.percentile(pooled, 98)),
    }


@pytest.fixture
def frames_out(frames_cfg) -> Path:
    """Run stage 5 and return the out/frames DIRECTORY path."""
    from land_pipeline.frames import run_frames

    run_frames(frames_cfg)
    return frames_cfg.out_dir / "frames"
