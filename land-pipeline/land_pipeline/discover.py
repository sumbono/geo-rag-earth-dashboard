"""Stage 1: discover — STAC search → out/items_manifest.json.

Verified live against Planetary Computer 2026-12-12: items carry
`landsat:wrs_path`/`landsat:wrs_row` (str or int), `platform`, and
`eo:cloud_cover`; `max_items=None` follows `next` links to completion
(pystac-client's historical default of 100 would silently truncate KSA).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from pystac_client import Client

from land_pipeline.config import PipelineConfig

COLLECTION = "landsat-c2-l2"
# bands the pipeline actually reads (accumulate); keeps the manifest slim
READ_BANDS = frozenset({"red", "nir08", "lwir", "lwir11", "qa_pixel"})


def run_discover(cfg: PipelineConfig) -> Path:
    client = Client.open(cfg.catalog_url)
    seen: dict[str, dict] = {}
    for year in cfg.years:
        search = client.search(
            collections=[COLLECTION],
            bbox=list(cfg.aoi_bbox),
            datetime=f"{year}-01-01/{year}-12-31",
            query={"eo:cloud_cover": {"lt": cfg.cloud_cover_max}},
            max_items=cfg.max_items,  # None → paginate to completion
        )
        for item in search.items():
            props = item.properties
            path = int(props["landsat:wrs_path"])   # verified live: 165/043 form
            row = int(props["landsat:wrs_row"])
            seen[item.id] = {
                "id": item.id,
                "datetime": props.get("datetime"),
                "platform": props.get("platform"),
                "tile_id": f"p{path:03d}r{row:03d}",
                "path": path,
                "row": row,
                "cloud_cover": props.get("eo:cloud_cover"),
                # only the bands the pipeline reads — the full asset dict
                # ballooned the KSA manifest to 743 MB (Tier-1 slimming:
                # ~100 MB, much lower parse RSS)
                "assets": {k: a.href for k, a in item.assets.items()
                           if k in READ_BANDS},
            }

    catalog = (
        "planetarycomputer"
        if "planetarycomputer" in cfg.catalog_url
        else urlparse(cfg.catalog_url).netloc
    )
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "catalog": catalog,
        "collections": [COLLECTION],
        "items": list(seen.values()),
    }
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    out = cfg.out_dir / "items_manifest.json"
    out.write_text(json.dumps(manifest, indent=1))
    return out
