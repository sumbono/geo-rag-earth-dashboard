"""Mock STAC payloads for discover tests (offline; shape mirrors live PC items)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import responses

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "local_catalog"


def make_item(
    item_id: str,
    *,
    dt: str,
    path: str,
    row: str,
    platform: str,
    cloud: float,
    assets: dict[str, str],
) -> dict:
    """A valid minimal STAC Item; assets values are hrefs (wrapped as asset dicts)."""
    return {
        "type": "Feature",
        "stac_version": "1.0.0",
        "stac_extensions": [],
        "id": item_id,
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [[46.0, 24.0], [47.0, 24.0], [47.0, 25.0], [46.0, 25.0], [46.0, 24.0]]
            ],
        },
        "bbox": [46.0, 24.0, 47.0, 25.0],
        "properties": {
            "datetime": dt,
            "platform": platform,
            "eo:cloud_cover": cloud,
            "landsat:wrs_path": path,
            "landsat:wrs_row": row,
        },
        "links": [],
        "assets": {
            k: {"href": v, "type": "image/tiff; application=geotiff"}
            for k, v in assets.items()
        },
    }


def _collection(features: list[dict], links: list[dict] | None = None) -> dict:
    return {"type": "FeatureCollection", "features": features, "links": links or []}


# Test 1: single L7 item over the 2010 search window.
STAC_SEARCH_FIXTURE = _collection(
    [
        make_item(
            "LE07_L2SP_165043_20100615_02_T1",
            dt="2010-06-15T05:10:00Z",
            path="165",
            row="043",
            platform="landsat-7",
            cloud=8.4,
            assets={"red": "https://fixture.local/le07_red.tif",
                    "nir08": "https://fixture.local/le07_nir.tif",
                    "lwir": "https://fixture.local/le07_lwir.tif",
                    "qa_pixel": "https://fixture.local/le07_qa.tif"},
        )
    ]
)

# Test 2 pagination: page 1 has 2 items + rel=next; page 2 has 1 item, no next.
_ITEM_2010_A = make_item(
    "LE07_L2SP_165043_20100701_02_T1",
    dt="2010-07-01T05:10:00Z", path="165", row="043", platform="landsat-7",
    cloud=5.0,
    assets={"lwir": "https://fixture.local/a_lwir.tif",
            "qa_pixel": "https://fixture.local/a_qa.tif"},
)
_ITEM_2010_B = make_item(
    "LE07_L2SP_166043_20100717_02_T1",
    dt="2010-07-17T05:10:00Z", path="166", row="043", platform="landsat-7",
    cloud=12.0,
    assets={"lwir": "https://fixture.local/b_lwir.tif",
            "qa_pixel": "https://fixture.local/b_qa.tif"},
)
_ITEM_2010_C = make_item(
    "LT05_L2SP_165043_20100802_02_T1",
    dt="2010-08-02T04:55:00Z", path="165", row="043", platform="landsat-5",
    cloud=3.0,
    assets={"lwir": "https://fixture.local/c_lwir.tif",
            "qa_pixel": "https://fixture.local/c_qa.tif"},
)

PAGE1 = _collection(
    [_ITEM_2010_A, _ITEM_2010_B],
    links=[{"rel": "next",
            "href": "https://fixture.local/stac/v1/search?page=2",
            "method": "GET"}],
)
PAGE2 = _collection([_ITEM_2010_C], links=[])


def make_landing(base: str) -> dict:
    """Minimal STAC API landing page with a rel=search link pystac-client needs."""
    return {
        "id": "mock-stac",
        "type": "Catalog",
        "stac_version": "1.0.0",
        "description": "mock landing for offline tests",
        "title": "mock",
        "conformsTo": [
            "https://api.stacspec.org/v1.0.0/core",
            "https://api.stacspec.org/v1.0.0/item-search",
            "https://api.stacspec.org/v1.0.0/item-search#query",
            "https://api.stacspec.org/v1.0.0/item-collection",
        ],
        "links": [
            {"rel": "self", "href": f"{base}/"},
            {"rel": "root", "href": f"{base}/"},
            {"rel": "search", "href": f"{base}/search",
             "type": "application/geo+json", "method": "POST"},
        ],
    }


def register_search(rsps, base: str, responder) -> None:
    """Register landing + GET/POST search on `rsps`; `responder(request) -> (status, headers, body_str)`."""
    rsps.add(responses.GET, re.compile(re.escape(base) + r"/?$"),
             json=make_landing(base))
    pattern = re.compile(re.escape(base) + r"/search.*")
    rsps.add_callback(responses.GET, pattern, callback=responder)
    rsps.add_callback(responses.POST, pattern, callback=responder)


def fc_body(fc: dict) -> str:
    return json.dumps(fc)
