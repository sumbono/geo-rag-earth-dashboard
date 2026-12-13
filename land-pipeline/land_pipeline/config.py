"""PipelineConfig — the frozen contract every stage consumes."""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path

_TUPLE_FIELDS = ("years", "aoi_bbox", "prefer_months", "baseline_years", "color_percentiles")
_PATH_FIELDS = ("out_dir", "fixtures_dir", "boundaries_path", "built_mask_path")


@dataclass(frozen=True)
class PipelineConfig:
    aoi_bbox: tuple[float, float, float, float]   # (w, s, e, n) decimal degrees
    years: tuple[int, ...]                        # default 2002..2026
    out_dir: Path                                 # default land-pipeline/out
    fixtures_dir: Path                            # default repo/fixtures/land-analysis
    catalog_url: str = "https://planetarycomputer.microsoft.com/api/stac/v1"
    boundaries_path: Path | None = None           # None → ensure_boundaries downloads
    built_mask_path: Path | None = None           # None → GHSL download; tests: fixture
    max_items: int | None = None                  # None = paginate to completion
    cloud_cover_max: float = 60.0
    max_scenes_per_tile_year: int = 6
    prefer_months: tuple[int, ...] = (6, 7, 8)    # JJA dry-season preference
    sensor_offsets_k: dict[str, float] | None = None  # {"landsat-5": 0.0, ...}
    keep_full_res: bool = False
    display_px: int = 2048                        # long side, EPSG:3857
    workers: int = 4                              # parallel tile-year processes
    green_ndvi_min: float = 0.2
    built_threshold: float = 0.5                  # GHSL built-surface fraction
    baseline_years: tuple[int, int] = (2002, 2010)
    color_percentiles: tuple[float, float] = (2.0, 98.0)


def load_config(path: Path) -> PipelineConfig:
    """Parse a JSON config file into PipelineConfig.

    Unknown keys raise ValueError — a typo'd key must never silently fall
    back to a default and change what the run computes.
    """
    raw = json.loads(path.read_text())
    known = {f.name for f in fields(PipelineConfig)}
    unknown = set(raw) - known
    if unknown:
        raise ValueError(f"unknown config keys in {path}: {sorted(unknown)}")

    coerced = dict(raw)
    for name in _TUPLE_FIELDS:
        if name in coerced:
            coerced[name] = tuple(coerced[name])
    for name in _PATH_FIELDS:
        if name in coerced and coerced[name] is not None:
            coerced[name] = Path(coerced[name])
    if "sensor_offsets_k" in coerced and coerced["sensor_offsets_k"] is None:
        coerced["sensor_offsets_k"] = {
            "landsat-5": 0.0, "landsat-7": 0.0, "landsat-8": 0.0, "landsat-9": 0.0
        }
    return PipelineConfig(**coerced)
