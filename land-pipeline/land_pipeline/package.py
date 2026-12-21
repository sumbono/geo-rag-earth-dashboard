"""Stage 6: package — ship the fixtures_dir product Plan 2 consumes.

manifest.json is written LAST: its `checksums` cover every other shipped
file, and every honesty field (generated_at, color_scale, frame_bounds,
sensors) is derived — never hardcoded — so the dashboard's method panel
cannot drift from the data.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from land_pipeline.boundaries import ATTRIBUTION, ensure_boundaries
from land_pipeline.config import PipelineConfig
from land_pipeline.grid import display_grid

LST_METHOD = ("USGS Landsat C2 L2 Surface Temperature product; "
              "DN*0.00341802+149.0 -> K -> degC; sensor offsets applied")
# ~55 m at the equator; keeps KSA ADM2 well under the 2 MB web budget
SIMPLIFY_TOLERANCE_DEG = 0.0007  # tuned so the SHIPPED KSA ADM2 file stays
# under the plan's2MB budget (0.0005 shipped2.24MB — review Important #2)

_SEED_COLUMNS = ["region_id", "year", "region_name", "mean_c",
                 "built_mean_c", "green_mean_c", "anomaly_c",
                 "warming_rate_c_per_yr"]


def _ols_slope(years: pd.Series, values: pd.Series) -> float:
    """OLS slope over FINITE points only (honest-NULL region-years drop
    out of the fit instead of poisoning it with NaN)."""
    y = years.to_numpy(dtype=float)
    v = values.to_numpy(dtype=float)
    ok = np.isfinite(v)
    if ok.sum() < 2:
        return float("nan")
    return float(np.polyfit(y[ok], v[ok], 1)[0])


def derive_metrics(table: pd.DataFrame,
                   baseline: tuple[int, int]) -> pd.DataFrame:
    """Add anomaly_c (vs baseline-year mean) and OLS warming rate per region."""
    out = table.copy()
    lo, hi = baseline
    base_means = (out[out["year"].between(lo, hi)]
                  .groupby("region_id")["mean_c"].mean())
    slopes = {rid: _ols_slope(g["year"], g["mean_c"])
              for rid, g in out.groupby("region_id")}
    out["anomaly_c"] = out["mean_c"] - out["region_id"].map(base_means)
    out["warming_rate_c_per_yr"] = out["region_id"].map(slopes)
    return out


def _sql_literal(value) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "NULL"
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    return repr(float(value))


def build_seed_sql(df: pd.DataFrame) -> str:
    """Idempotent DDL+DML; PRIMARY KEY (region_id, year) makes the
    ON CONFLICT DO NOTHING actually conflict-safe on re-run."""
    header = (
        "CREATE TABLE IF NOT EXISTS analysis_region_year (\n"
        "    region_id TEXT NOT NULL,\n"
        "    year INTEGER NOT NULL,\n"
        "    region_name TEXT,\n"
        "    mean_c DOUBLE PRECISION,\n"       # NULL = honest zero-coverage year
        "    built_mean_c DOUBLE PRECISION,\n"
        "    green_mean_c DOUBLE PRECISION,\n"
        "    anomaly_c DOUBLE PRECISION,\n"    # NULL when mean_c is NULL
        "    warming_rate_c_per_yr DOUBLE PRECISION,\n"  # NULL if <2 finite years
        "    PRIMARY KEY (region_id, year)\n"
        ");\n\n"
    )
    values = ",\n".join(
        "(" + ", ".join(_sql_literal(row[c]) for c in _SEED_COLUMNS) + ")"
        for _, row in df[_SEED_COLUMNS].iterrows()
    )
    return (
        header
        + f"INSERT INTO analysis_region_year ({', '.join(_SEED_COLUMNS)})\n"
        + f"VALUES\n{values}\n"
        + "ON CONFLICT (region_id, year) DO NOTHING;\n"
    )


def run_package(cfg: PipelineConfig) -> Path:
    fx = cfg.fixtures_dir
    fx.mkdir(parents=True, exist_ok=True)

    table = pd.read_csv(cfg.out_dir / "zonal_final.csv")
    derived = derive_metrics(table, cfg.baseline_years)
    (fx / "seed.sql").write_text(build_seed_sql(derived))

    regions = gpd.read_file(ensure_boundaries(cfg)).to_crs("EPSG:4326")
    regions["geometry"] = regions.geometry.simplify(
        SIMPLIFY_TOLERANCE_DEG, preserve_topology=True)

    # stats attached per spec §6a ("simplified governorate GeoJSON with
    # stats attached"): latest-year snapshot + per-region trend + NULL
    # count; the full per-year series lives in seed.sql
    latest_year = max(cfg.years)
    latest = derived[derived["year"] == latest_year].set_index("region_id")
    nulls = derived.assign(_n=derived["mean_c"].isna()).groupby(
        "region_id")["_n"].sum()
    regions["stats_year"] = latest_year
    for col in ("mean_c", "built_mean_c", "green_mean_c", "anomaly_c",
                "warming_rate_c_per_yr"):
        regions[col] = [None if pd.isna(v) else float(v)
                        for v in regions["region_id"].map(latest[col])]
    regions["null_years"] = (regions["region_id"].map(nulls)
                             .fillna(0).astype(int))
    regions.to_file(fx / "regions.geojson", driver="GeoJSON")

    shutil.copy(cfg.out_dir / "color_scale.json", fx / "color_scale.json")
    shutil.copytree(cfg.out_dir / "frames", fx / "frames", dirs_exist_ok=True)
    shutil.copytree(cfg.out_dir / "animation", fx / "animation",
                    dirs_exist_ok=True)

    items = json.loads((cfg.out_dir / "items_manifest.json").read_text())
    sensors = sorted({i["platform"] for i in items["items"]
                      if i.get("platform")})
    color = json.loads((fx / "color_scale.json").read_text())
    grid = display_grid(cfg)

    checksums: dict[str, str] = {}
    for path in sorted(fx.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            rel = str(path.relative_to(fx))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            checksums[rel] = f"sha256:{digest}"

    manifest = {
        "product": "land-analysis",
        "aoi": "SAU",
        "years": list(cfg.years),
        "generated_at": datetime.now(UTC).isoformat(),
        # Honest fields (Plan 2 Task 11): the source pixels are 30 m; the
        # shipped frames are display-grid sized — never conflate the two.
        "source_resolution_m": 30,
        "frame_size_px": [grid.width, grid.height],
        "sensors": sensors,
        "catalog": "planetarycomputer/landsat-c2-l2",
        "lst_method": LST_METHOD,
        "sensor_offsets_k": cfg.sensor_offsets_k or {},
        "baseline_years": list(cfg.baseline_years),
        "color_scale": color,
        "frame_bounds": list(grid.bounds_wgs84),
        # Licensing ruling (user, 2026-12-20): name GHSL/JRC alongside
        # Landsat/USGS and geoBoundaries.
        "attribution": f"Landsat: USGS; {ATTRIBUTION}; GHSL: JRC (CC BY 4.0)",
        "not_used": "Google Earth Engine",
        "selection_method": (
            "<=2 least-cloudy Landsat scenes per tile-year, dry-season "
            "(JJA) months sorted first; median composite of QA-cleared "
            "pixels"),
        "known_limitations": [
            ("mean_c is a JJA-preferred clear-sky <=2-scene composite, "
             "not a calendar-year mean"),
            ("country-mean dip ~7.8C at 2003 (L5 scene count collapses "
             "2028->158) is a sensor-era artifact, not fully attributed "
             "- treat early-2000s swings as instrumental, not climate"),
            ("Ar Rayth (Jazan) has NULL mean_c in 2012: its two "
             "dry-season scenes were fully clouded over the governorate"),
            ("sensor_offsets_k is {} (cross-sensor calibration not run); "
             "warming rates span Landsat 5/7/8/9 unharmonized"),
            ("corrupt upstream band files (HTML payloads) were dropped "
             "per-scene; drops are logged during the run"),
        ],
        "checksums": checksums,
    }
    (fx / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return fx
