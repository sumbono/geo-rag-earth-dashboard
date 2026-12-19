"""One-off helper: estimate cross-sensor LST offsets from overlap years.

Runs the same composites as run_accumulate but grouped per platform, on
(tile, year) cells where ≥2 platforms overlap, and prints a
`sensor_offsets_k` JSON block for the config. Defaults stay 0.0 — offsets
are only meaningful once a real full run has produced overlap data.

Usage (from land-pipeline/):
    .venv/bin/python -m land_pipeline.calibrate_offsets --config config/ksa-default.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from land_pipeline.accumulate import compute_tile_year
from land_pipeline.config import PipelineConfig, load_config


def estimate_offsets(cfg: PipelineConfig) -> dict[str, float]:
    manifest = json.loads((cfg.out_dir / "items_manifest.json").read_text())
    items = {i["id"]: i for i in manifest["items"]}
    selected = json.loads((cfg.out_dir / "selected_scenes.json").read_text())

    diffs: dict[str, list[float]] = {}
    for tile, years in sorted(selected["tile_years"].items()):
        for year in sorted(years):
            if int(year) not in cfg.years:
                continue
            scenes = [items[sid] for sid in years[year]["scenes"]]
            comp = compute_tile_year(cfg, scenes, {},
                                     with_platform_means=True)
            means = comp["per_platform_means"]
            if len(means) < 2:
                continue
            # reference = landsat-8 when present, else the platform with the
            # most scenes in the cell (stable arbitrary choice)
            ref = "landsat-8" if "landsat-8" in means else min(means)
            for plat, val in means.items():
                if plat == ref:
                    continue
                diffs.setdefault(plat, []).append(means[ref] - val)

    return {plat: round(float(np.mean(v)), 3) for plat, v in sorted(diffs.items())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/ksa-default.json")
    args = parser.parse_args(argv)
    cfg = load_config(Path(args.config))
    offsets = estimate_offsets(cfg)
    if not offsets:
        print("no overlap cells with >=2 platforms — keeping defaults 0.0",
              file=sys.stderr)
        offsets = {}
    print(json.dumps({"sensor_offsets_k": offsets}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
