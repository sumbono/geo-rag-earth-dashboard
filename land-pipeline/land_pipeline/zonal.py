"""Stage 4: zonal — sum/count-weighted finalize → out/zonal_final.csv.

Means are ALWAYS computed as (Σsum / Σcount) across tiles — a mean-of-means
would bias any region split across scene windows. `built_mean_c` /
`green_mean_c` are null (not 0) when their count is 0; a region-YEAR
with count_c == 0 is an honest NULL (logged), while a region with zero
count in EVERY year fails loudly (CheckpointError).
"""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

from land_pipeline.boundaries import ensure_boundaries
from land_pipeline.config import PipelineConfig
from land_pipeline.errors import CheckpointError

_MEAN_COLS = {
    "mean_c": ("sum_c", "count_c"),
    "built_mean_c": ("sum_built_c", "count_built_c"),
    "green_mean_c": ("sum_green_c", "count_green_c"),
}


def finalize_zonal(table: pd.DataFrame) -> pd.DataFrame:
    """Group tile-partials to region×year grain and divide once.

    A region-YEAR with zero valid pixels becomes an honest NULL (observed
    reality: cap-2 + dry-season-first shortlisting left Ar Rayth with only
    two summer scenes in 2012, both fully clouded over its mountain
    footprint — one NULL beats a fabricated mean or a pipeline abort). A
    region with zero count across ALL years means it was never covered at
    all — that is a real defect and raises.
    """
    group_cols = ["region_id", "year"] if "year" in table.columns else ["region_id"]
    sums = table.groupby(group_cols, as_index=False).sum(numeric_only=True)

    dead = sums.groupby("region_id")["count_c"].sum()
    dead = dead[dead == 0].index
    if len(dead):
        raise CheckpointError(
            f"region(s) with zero valid pixels in EVERY year: "
            f"{sorted(str(d) for d in dead)}")
    empty_years = sums.loc[sums["count_c"] == 0, ["region_id", "year"]]
    if len(empty_years):
        print(f"land_pipeline: honest NULL(s) for zero-coverage region-years: "
              f"{empty_years.to_dict('records')}", file=sys.stderr, flush=True)

    for out_col, (s_col, c_col) in _MEAN_COLS.items():
        counts = sums[c_col]
        sums[out_col] = sums[s_col] / counts.where(counts > 0)  # NaN where 0

    if "region_name" in table.columns:
        names = table.groupby("region_id")["region_name"].first()
        sums["region_name"] = sums["region_id"].map(names)
    return sums


def run_zonal(cfg: PipelineConfig) -> Path:
    boundaries = ensure_boundaries(cfg)
    regions = gpd.read_file(boundaries)
    table = pd.read_csv(cfg.out_dir / "analysis_table.csv")
    table = table.merge(
        regions[["region_id", "region_name"]], on="region_id", how="left")
    final = finalize_zonal(table)
    out = cfg.out_dir / "zonal_final.csv"
    final.to_csv(out, index=False)
    return out
