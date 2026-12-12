"""Stage 2: select — per tile-year scene shortlist → out/selected_scenes.json.

Sorts by dry-season preference (cfg.prefer_months) then cloud cover, caps at
cfg.max_scenes_per_tile_year, and raises NoScenesError for any configured
year that a manifest tile has zero scenes for — a silent gap would fabricate
spatial coverage (no-fake-numbers rule).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from land_pipeline.config import PipelineConfig
from land_pipeline.errors import NoScenesError


def _month(iso_dt: str) -> int:
    return datetime.fromisoformat(iso_dt).month


def run_select(cfg: PipelineConfig) -> Path:
    manifest = json.loads((cfg.out_dir / "items_manifest.json").read_text())
    items = manifest["items"]

    # group: (tile_id, year) -> [item, ...]
    groups: dict[tuple[str, int], list[dict]] = {}
    for item in items:
        year = int(item["datetime"][:4])
        groups.setdefault((item["tile_id"], year), []).append(item)

    tiles = sorted({t for t, _ in groups})

    # Every tile the manifest knows about must have scenes for every
    # configured year — otherwise that tile-year would silently vanish.
    for tile in tiles:
        for year in cfg.years:
            if not groups.get((tile, year)):
                raise NoScenesError(year, tile)

    tile_years: dict[str, dict[str, dict]] = {}
    for (tile, year), scenes in groups.items():
        if year not in cfg.years:
            continue
        scenes.sort(key=lambda s: (
            0 if _month(s["datetime"]) in cfg.prefer_months else 1,
            s["cloud_cover"] if s["cloud_cover"] is not None else 999.0,
        ))
        chosen = scenes[: cfg.max_scenes_per_tile_year]
        tile_years.setdefault(tile, {})[str(year)] = {
            "scenes": [s["id"] for s in chosen],
            "cloud_cover": [s["cloud_cover"] for s in chosen],
        }

    out = cfg.out_dir / "selected_scenes.json"
    out.write_text(json.dumps({"tile_years": tile_years}, indent=1))
    return out
