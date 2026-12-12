"""Stage 3: accumulate — streaming mask/composite/LST → zonal sums + buffers.

Per (tile, year) from selected_scenes.json: read the scene windows, union
mask, median-composite, LST (C2 L2 ST band is already USGS LST — Option A,
no pylandtemp), classify built/green, accumulate per-governorate sum/count
via rasterstats, resample into the year's display buffer, checkpoint.

State (`<year>_state.npz`) holds BOTH the per-region accumulators AND the
year's display buffer — a resume that restored only the sums would
double-merge re-processed tiles into the buffer.

Disk budget (D7/D11): the full 30 m country grid is never written; only
accumulators (O(regions)), display buffers (~16 MB/year) and checkpoints
live under out/.
"""

from __future__ import annotations

import json
import time
import warnings
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import planetary_computer
import rasterio
import rasterstats
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window
from rasterio.windows import from_bounds as window_from_bounds

from land_pipeline.boundaries import ensure_boundaries
from land_pipeline.config import PipelineConfig
from land_pipeline.grid import display_grid

SR_SCALE, SR_OFFSET = 0.0000275, -0.2     # C2 L2 surface reflectance
ST_SCALE, ST_OFFSET = 0.00341802, 149.0   # C2 L2 thermal → Kelvin
GHSL_URL = (
    "https://jrc-ghsl.s3.eu-central-1.amazonaws.com/ghs-built-s/r2023a/"
    "54009/100m/2025/GHS_BUILT_S_E2025_GLOBE_R2023A_54009_100_V1_0.tif"
)
GHSL_NODATA = 65535
NODATA = -9999.0
COLUMNS = ["sum_c", "count_c", "sum_built_c", "count_built_c",
           "sum_green_c", "count_green_c", "sum_ndvi", "count_ndvi"]


def scale_st_dn(dn: np.ndarray) -> np.ndarray:
    """Raw thermal DN → Kelvin (C2 L2 ST scale constants)."""
    return dn.astype("float64") * ST_SCALE + ST_OFFSET


def scale_sr_dn(dn: np.ndarray) -> np.ndarray:
    """Raw SR DN → surface reflectance."""
    return dn.astype("float64") * SR_SCALE + SR_OFFSET


def qa_mask(qa: np.ndarray) -> np.ndarray:
    """True = valid pixel. Bits 0–4 of QA_PIXEL must all be clear.

    Bit 0 is FILL (no data): the L5 fixture proves why — fill pixels carry
    DN=0 → −124 °C, which would poison every statistic (ledgered ruling;
    the plan text said bits 1–4 only).
    """
    return (qa.astype(np.uint16) & 0b11111) == 0


def thermal_key(platform: str) -> str:
    """C2 L2 has a single thermal band per scene (verified live 2026-12-12):
    `lwir` for landsat-5/7, `lwir11` for landsat-8/9 (no ST_B11 exists)."""
    return "lwir" if platform in ("landsat-5", "landsat-7") else "lwir11"


def _signed(href: str) -> str:
    """Sign PC/Azure asset URLs before opening.

    `planetary_computer.sign` passes foreign URLs (S3, etc.) through
    unchanged, so every http(s) href can be offered to it. The previous
    condition required "planetarycomputer" IN the URL — but PC assets live
    on *.blob.core.windows.net, so real runs opened unsigned private blobs
    and died with Azure 409 (Task 9 preflight; regression test pins this).
    """
    if href.startswith(("http://", "https://")):
        return planetary_computer.sign(href)
    return href


def _open(href: str):
    """rasterio.open with the URL in the error and cloud-friendly retries.

    Real-run preflight hit Azure HTTP 409 on first contact; each retry
    re-signs (fresh SAS) with backoff. Local fixture paths pass through
    after one attempt.
    """
    last: Exception | None = None
    for attempt in range(3):
        try:
            return rasterio.open(_signed(href))
        except Exception as exc:  # noqa: BLE001 - retried then re-raised loud
            last = exc
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(
        f"failed to open after 3 attempts: {href} | last error: {last!r}"
    ) from last


def _median(arrays: list[np.ndarray], valid: np.ndarray) -> np.ndarray:
    stack = np.stack([np.where(valid, a, np.nan) for a in arrays])
    with warnings.catch_warnings():
        # all-invalid columns legitimately yield "Mean of empty slice"
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(stack, axis=0)


def _aoi_window(src: rasterio.DatasetReader, aoi_wgs84: tuple) -> Window:
    w, s, e, n = aoi_wgs84
    tw = transform_bounds("EPSG:4326", src.crs, w, s, e, n, densify_pts=21)
    win = window_from_bounds(*tw, transform=src.transform)
    win = win.round_offsets(op="floor").round_lengths(op="ceil")
    full = Window(0, 0, src.width, src.height)
    return win.intersection(full)


def _read_scene(item: dict, window: Window) -> dict:
    assets = item["assets"]
    plat = item["platform"]
    with _open(assets["qa_pixel"]) as src:
        qa = src.read(1, window=window)
        transform = src.window_transform(window)
        crs = src.crs
    with _open(assets["red"]) as src:
        red = scale_sr_dn(src.read(1, window=window))
    with _open(assets["nir08"]) as src:
        nir = scale_sr_dn(src.read(1, window=window))
    with _open(assets[thermal_key(plat)]) as src:
        st_k = scale_st_dn(src.read(1, window=window))
    return {"qa": qa, "red": red, "nir": nir, "st_k": st_k,
            "platform": plat, "transform": transform, "crs": crs}


def _built_on_grid(cfg: PipelineConfig, shape: tuple[int, int], transform,
                   crs, aoi_wgs84: tuple) -> np.ndarray:
    """Built-up surface fraction on the tile grid (nan where unknown).

    Config override (tests) is read directly; production does a windowed
    range-read of the verified GHSL COG (bucket jrc-ghsl, R2023A/E2025).
    """
    height, width = shape
    if cfg.built_mask_path is not None:
        with rasterio.open(cfg.built_mask_path) as src:
            if src.transform == transform and src.crs == crs:
                return src.read(1).astype("float32")
            dst = np.full(shape, np.nan, dtype="float32")
            reproject(src.read(1).astype("float32"), dst,
                      src_transform=src.transform, src_crs=src.crs,
                      dst_transform=transform, dst_crs=crs,
                      src_nodata=np.nan, dst_nodata=np.nan,
                      resampling=Resampling.nearest)
            return dst
    with rasterio.open(GHSL_URL) as src:
        tw = transform_bounds("EPSG:4326", src.crs, *aoi_wgs84, densify_pts=21)
        win = window_from_bounds(*tw, transform=src.transform)
        win = win.round_offsets(op="floor").round_lengths(op="ceil")
        win = win.intersection(Window(0, 0, src.width, src.height))
        raw = src.read(1, window=win).astype("float32")
        frac = np.where(raw == GHSL_NODATA, np.nan, raw / 10000.0)
        dst = np.full((height, width), np.nan, dtype="float32")
        reproject(frac, dst, src_transform=src.window_transform(win),
                  src_crs=src.crs, dst_transform=transform, dst_crs=crs,
                  src_nodata=np.nan, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
        return dst


def _zonal_pass(regions: gpd.GeoDataFrame, values: np.ndarray,
                valid: np.ndarray, transform) -> list[tuple[float, int]]:
    filled = np.where(valid & np.isfinite(values), values, NODATA
                      ).astype("float32")
    stats = rasterstats.zonal_stats(regions, filled, affine=transform,
                                    stats=["sum", "count"], nodata=NODATA)
    return [(float(s.get("sum") or 0.0), int(s.get("count") or 0)) for s in stats]


def _state_path(cfg: PipelineConfig, year: int) -> Path:
    return cfg.out_dir / "checkpoints" / "accumulate" / f"{year}_state.npz"


def _done_path(cfg: PipelineConfig, year: int, tile: str) -> Path:
    return cfg.out_dir / "checkpoints" / "accumulate" / f"{year}_{tile}.done"


def _load_or_init_state(cfg: PipelineConfig, year: int, region_ids: list[str],
                        grid) -> tuple[np.ndarray, np.ndarray, set[str]]:
    path = _state_path(cfg, year)
    if path.exists():
        state = np.load(path, allow_pickle=False)
        saved_ids = [str(x) for x in state["region_ids"]]
        if saved_ids != region_ids:
            raise RuntimeError(
                f"region list changed for {year}: {saved_ids} != {region_ids}")
        done = {str(x) for x in state["done"]}
        return state["accum"], state["buffer"], done
    accum = np.zeros((len(region_ids), len(COLUMNS)), dtype="float64")
    buffer = np.full((grid.height, grid.width), np.nan, dtype="float32")
    return accum, buffer, set()


def _save_state(cfg: PipelineConfig, year: int, region_ids: list[str],
                accum: np.ndarray, buffer: np.ndarray, done: set[str]) -> None:
    path = _state_path(cfg, year)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path,
             region_ids=np.array(region_ids),
             accum=accum,
             buffer=buffer,
             done=np.array(sorted(done)))


def _common_window(cfg: PipelineConfig, scenes: list[dict]) -> Window:
    """AOI∩scene window INTERSECTED across every scene of the tile-year.

    Scenes can have different raster extents (verified: a tile-year mixed
    sizes → naive scenes[0]-window reads returned clipped, unequal arrays
    and np.logical_and.reduce died). The union mask keeps only pixels valid
    in ALL scenes, so the intersection is exactly the usable footprint.
    """
    common: Window | None = None
    for item in scenes:
        with _open(item["assets"]["qa_pixel"]) as src:
            win = _aoi_window(src, cfg.aoi_bbox)
        common = win if common is None else common.intersection(win)
    if common is None or common.width <= 0 or common.height <= 0:
        raise RuntimeError(
            f"no common window across {len(scenes)} scenes "
            f"(first: {scenes[0]['id']})")
    return common


def compute_tile_year(cfg: PipelineConfig, scenes: list[dict],
                      offsets: dict[str, float]) -> dict:
    """Composite one (tile, year)'s scenes → arrays + per-platform means.

    Shared by run_accumulate and calibrate_offsets.
    """
    window = _common_window(cfg, scenes)
    reads = [_read_scene(item, window) for item in scenes]

    # Same window object must land on the same ground in every scene —
    # C2 renders onto a common per-zone grid, but assert rather than assume.
    ref = reads[0]["transform"]
    for r in reads[1:]:
        if r["transform"] != ref or r["crs"] != reads[0]["crs"]:
            raise RuntimeError(
                f"scene grid mismatch in tile-year: {scenes[0]['id']} vs "
                f"another scene (transform/crs differ) — needs resampling")

    valid = np.logical_and.reduce([qa_mask(r["qa"]) for r in reads])
    red_c = _median([r["red"] for r in reads], valid)
    nir_c = _median([r["nir"] for r in reads], valid)
    st_c = _median(
        [r["st_k"] + offsets.get(r["platform"], 0.0) for r in reads], valid)

    denom = nir_c + red_c
    ndvi = np.where(np.abs(denom) > 1e-6, (nir_c - red_c) / denom, np.nan)
    lst_c = st_c - 273.15

    # per-platform composite means (for calibrate_offsets)
    per_platform: dict[str, float] = {}
    for plat in sorted({r["platform"] for r in reads}):
        subset = [r for r in reads if r["platform"] == plat]
        plat_valid = np.logical_and.reduce([qa_mask(r["qa"]) for r in subset])
        st_plat = _median(
            [r["st_k"] + offsets.get(r["platform"], 0.0) for r in subset],
            plat_valid,
        ) - 273.15
        if np.isfinite(st_plat).any():
            per_platform[plat] = float(np.nanmean(st_plat))

    transform = reads[0]["transform"]
    crs = reads[0]["crs"]
    built = _built_on_grid(cfg, valid.shape, transform, crs, cfg.aoi_bbox)
    green = np.isfinite(ndvi) & (ndvi >= cfg.green_ndvi_min)

    return {
        "valid": valid, "lst_c": lst_c, "ndvi": ndvi,
        "built": np.isfinite(built) & (built >= cfg.built_threshold),
        "green": green, "transform": transform, "crs": crs,
        "per_platform_means": per_platform,
    }


def run_accumulate(cfg: PipelineConfig) -> Path:
    boundaries = ensure_boundaries(cfg)
    regions = gpd.read_file(boundaries)
    if "region_id" not in regions.columns:
        raise RuntimeError(f"no region_id column in {boundaries}")
    region_ids = [str(r) for r in regions["region_id"]]

    manifest = json.loads((cfg.out_dir / "items_manifest.json").read_text())
    items = {i["id"]: i for i in manifest["items"]}
    selected = json.loads((cfg.out_dir / "selected_scenes.json").read_text())
    grid = display_grid(cfg)
    offsets = cfg.sensor_offsets_k or {}

    ckpt = cfg.out_dir / "checkpoints" / "accumulate"
    ckpt.mkdir(parents=True, exist_ok=True)
    display_dir = cfg.out_dir / "display"
    display_dir.mkdir(parents=True, exist_ok=True)

    for year in cfg.years:
        accum, buffer, done = _load_or_init_state(cfg, year, region_ids, grid)
        year_tiles = {
            tile: years[str(year)]
            for tile, years in selected["tile_years"].items()
            if str(year) in years
        }
        for tile in sorted(year_tiles):
            if tile in done:
                # state npz is the authoritative skip record; rewrite a
                # missing marker so ops can trust the .done files
                _done_path(cfg, year, tile).write_text("done")
                continue
            entry = year_tiles[tile]
            scenes = [items[sid] for sid in entry["scenes"]]
            comp = compute_tile_year(cfg, scenes, offsets)
            valid, lst = comp["valid"], comp["lst_c"]

            regions_crs = (regions.to_crs(comp["crs"])
                           if regions.crs != comp["crs"] else regions)
            passes = [
                _zonal_pass(regions_crs, lst, valid, comp["transform"]),
                _zonal_pass(regions_crs, lst,
                            valid & comp["built"], comp["transform"]),
                _zonal_pass(regions_crs, lst,
                            valid & comp["green"], comp["transform"]),
                _zonal_pass(regions_crs, comp["ndvi"], valid,
                            comp["transform"]),
            ]
            for i in range(len(region_ids)):
                for p in range(len(passes)):
                    s, c = passes[p][i]
                    accum[i, 2 * p] += s
                    accum[i, 2 * p + 1] += c

            warped = np.full((grid.height, grid.width), np.nan, dtype="float32")
            reproject(lst.astype("float32"), warped,
                      src_transform=comp["transform"], src_crs=comp["crs"],
                      dst_transform=grid.transform, dst_crs="EPSG:3857",
                      src_nodata=np.nan, dst_nodata=np.nan,
                      resampling=Resampling.average)
            buffer = np.where(np.isfinite(warped), warped, buffer)

            done.add(tile)
            _save_state(cfg, year, region_ids, accum, buffer, done)
            _done_path(cfg, year, tile).write_text("done")

        np.save(display_dir / f"{year}.npy", buffer)

    # Assemble the long table from final states (re-load: cheap, authoritative)
    rows = []
    for year in cfg.years:
        accum, _, _ = _load_or_init_state(cfg, year, region_ids, grid)
        for i, rid in enumerate(region_ids):
            row = {"region_id": rid, "year": year}
            row.update({c: accum[i, j] for j, c in enumerate(COLUMNS)})
            rows.append(row)
    out = cfg.out_dir / "analysis_table.csv"
    pd.DataFrame(rows, columns=["region_id", "year", *COLUMNS]).to_csv(
        out, index=False)
    return out
