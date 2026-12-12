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
