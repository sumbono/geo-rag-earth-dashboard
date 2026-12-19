"""geoBoundaries ADM2 download (API verified live 2026-12-12)."""

from __future__ import annotations

import json
from pathlib import Path

import requests

from land_pipeline.config import PipelineConfig

ATTRIBUTION = "Boundaries: geoBoundaries (CC BY-SA 2.0)"
API_URL = "https://www.geoboundaries.org/api/current/gbOpen/SAU/ADM2/"
TIMEOUT = (30, 180)


def ensure_boundaries(cfg: PipelineConfig) -> Path:
    """Return the ADM2 boundary file: config override, cache, or download.

    Stage 3's first action — accumulation is per-region and cannot run
    without boundaries.
    """
    if cfg.boundaries_path is not None:
        return cfg.boundaries_path

    dest = cfg.out_dir / "boundaries" / "sau_adm2.geojson"
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)

    meta = requests.get(API_URL, timeout=TIMEOUT)
    meta.raise_for_status()
    gj_url = meta.json()["gjDownloadURL"]  # direct .geojson, verified 200
    geo = requests.get(gj_url, timeout=TIMEOUT)
    geo.raise_for_status()
    data = geo.json()

    # Normalize geoBoundaries properties to the pipeline's region keys.
    for feature in data.get("features", []):
        props = feature.setdefault("properties", {})
        props["region_id"] = props.get("shapeID") or props.get("region_id")
        props["region_name"] = props.get("shapeName") or props.get("region_name")

    dest.write_text(json.dumps(data))
    return dest
