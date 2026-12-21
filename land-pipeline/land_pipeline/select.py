"""Stage 2: select — per tile-year scene shortlist → out/selected_scenes.json.

Sorts by dry-season preference (cfg.prefer_months) then cloud cover, caps at
cfg.max_scenes_per_tile_year. NoScenesError is YEAR-GLOBAL: a configured
year with zero scenes across the WHOLE manifest raises (tile="*") — per-tile
gaps are normal and fill the spatial mosaic, but a year with no scenes at
all would fabricate the time series (no-fake-numbers rule).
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
        assets = item.get("assets") or {}
        # L2SR products (SR-only, no thermal band) cannot contribute LST —
        # 20 of them were in the real manifest and crashed accumulate with
        # KeyError: 'lwir' (Task 9). LST shortlist = thermal-capable only.
        if "lwir" not in assets and "lwir11" not in assets:
            continue
        year = int(item["datetime"][:4])
        groups.setdefault((item["tile_id"], year), []).append(item)

    # A configured year with ZERO scenes ANYWHERE is fatal. Individual
    # tile-year gaps are legitimate data reality — edge tiles can lack
    # usable scenes an entire year (verified live 2026-12-12: 21 KSA edge
    # tiles have no 2002 scene at all; p158r045 exists only in 2023) — and
    # are recorded implicitly by absence. The coverage correctness gate is
    # zonal's region-level zero-count CheckpointError (Task 5).
    for year in cfg.years:
        if not any(y == year for _, y in groups):
            raise NoScenesError(year, "*")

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
