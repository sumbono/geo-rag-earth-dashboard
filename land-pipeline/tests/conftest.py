"""Shared fixtures for land-pipeline tests (grows with each task)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import responses
from land_pipeline.config import PipelineConfig
from stac_fixtures import FIXTURES_DIR, fc_body, register_search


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
def ksa_cfg_local(tmp_path: Path):
    """Config pointed at a mock STAC endpoint serving the committed local catalog.

    The mock lives in the fixture (not the test) because the brief's local
    catalog test has no @responses.activate decorator — pystac-client cannot
    open a local directory as a STAC API, so fixture items are served through
    the mocked HTTP layer with asset hrefs pointing at committed COGs.
    """
    mock = responses.RequestsMock(assert_all_requests_are_fired=False)
    mock.start()
    try:
        cfg = PipelineConfig(
            aoi_bbox=(46.0, 24.0, 47.0, 25.0),
            years=(2010, 2020, 2021),
            out_dir=tmp_path / "out",
            fixtures_dir=tmp_path / "fx",
            catalog_url="https://fixture.local/stac/v1",
        )

        items: list[dict] = []
        for name in ("items_l8.json", "items_l5.json"):
            path = FIXTURES_DIR / name
            if path.exists():
                items.extend(json.loads(path.read_text())["features"])

        def responder(request):
            body = fc_body({"type": "FeatureCollection",
                            "features": items, "links": []})
            return (200, {"Content-Type": "application/json"}, body)

        register_search(mock, cfg.catalog_url, responder)
        yield cfg
    finally:
        mock.stop()
