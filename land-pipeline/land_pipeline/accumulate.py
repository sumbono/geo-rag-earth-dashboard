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
import traceback
import warnings
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import planetary_computer
import rasterio
import rasterstats
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window
from rasterio.windows import bounds as win_bounds
from rasterio.windows import from_bounds as window_from_bounds
from rasterio.windows import transform as win_transform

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
_GHSL_HANDLE: dict[str, rasterio.DatasetReader] = {}


def _ghsl_src() -> rasterio.DatasetReader:
    """Process-local cached GHSL handle (one open per worker process,
    not one per tile — VSICurl header refetches were a hot-path cost)."""
    src = _GHSL_HANDLE.get("src")
    if src is None:
        src = rasterio.open(GHSL_URL)
        _GHSL_HANDLE["src"] = src
    return src
NODATA = -9999.0
COLUMNS = ["sum_c", "count_c", "sum_built_c", "count_built_c",
           "sum_green_c", "count_green_c", "sum_ndvi", "count_ndvi"]


def scale_st_dn(dn: np.ndarray) -> np.ndarray:
    """Raw thermal DN → Kelvin (C2 L2 ST scale constants).

    Math in float64 (exact enough at these magnitudes), stored as
    float32: six scenes × three bands in f64 was ~7 GB of reads —
    the memory the background-reaper killed us for (Tier-1).
    """
    return (dn.astype("float64") * ST_SCALE + ST_OFFSET).astype("float32")


def scale_sr_dn(dn: np.ndarray) -> np.ndarray:
    """Raw SR DN → surface reflectance (float32 storage, f64 math)."""
    return (dn.astype("float64") * SR_SCALE + SR_OFFSET).astype("float32")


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
    stack = np.stack([np.where(valid, a, np.nan).astype("float32",
                                                       copy=False)
                      for a in arrays])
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


def _scene_meta(cfg: PipelineConfig, item: dict) -> dict:
    """Per-scene window/grid facts (one QA open each)."""
    with _open(item["assets"]["qa_pixel"]) as src:
        aoi_win = _aoi_window(src, cfg.aoi_bbox)
        grid_t = src.transform
        crs = src.crs
    aoi_t = win_transform(aoi_win, grid_t)
    b = win_bounds(aoi_win, aoi_t)
    return {
        "item": item,
        "aoi_win": aoi_win,
        "aoi_t": aoi_t,
        "grid_t": grid_t,
        "crs": crs,
        "bounds4326": transform_bounds(crs, "EPSG:4326", *b, densify_pts=21),
    }


def _reproject(arr: np.ndarray, *, src_t, src_crs, dst_t, dst_crs,
               shape: tuple[int, int], resampling, dst_fill,
               src_nodata=None) -> np.ndarray:
    dst = np.full(shape, dst_fill, dtype=arr.dtype)
    kwargs: dict = {"src_transform": src_t, "src_crs": src_crs,
                        "dst_transform": dst_t, "dst_crs": dst_crs,
                        "resampling": resampling, "dst_nodata": dst_fill}
    if src_nodata is not None:
        kwargs["src_nodata"] = src_nodata
    reproject(arr, dst, **kwargs)
    return dst


def _read_scene_aligned(meta: dict, ref: dict) -> dict:
    """Read one scene and put it on ref's grid.

    Same-grid scenes (the common case) read the ref window natively;
    mis-gridded scenes (real: a 2002 tile-year mixed transforms) are
    resampled — QA with nearest (bit flags must not interpolate), SR/ST
    with bilinear after DN0→nan so fill never smears.
    """
    item = meta["item"]
    assets = item["assets"]
    plat = item["platform"]
    native = (meta["crs"] == ref["crs"]
              and meta["grid_t"] == ref["grid_t"])
    win = ref["aoi_win"] if native else meta["aoi_win"]

    with _open(assets["qa_pixel"]) as src:
        qa = src.read(1, window=win)
    with _open(assets["red"]) as src:
        red = src.read(1, window=win)
    with _open(assets["nir08"]) as src:
        nir = src.read(1, window=win)
    with _open(assets[thermal_key(plat)]) as src:
        st = src.read(1, window=win)

    if not native:
        shape = (ref["aoi_win"].height, ref["aoi_win"].width)
        common = {"src_t": meta["aoi_t"], "src_crs": meta["crs"],
                      "dst_t": ref["out_t"], "dst_crs": ref["crs"], "shape": shape}
        qa = _reproject(qa.astype("uint16"), resampling=Resampling.nearest,
                        dst_fill=np.uint16(0xFFFF), **common)
        red = _reproject(np.where(red == 0, np.nan, red.astype("float32")),
                         resampling=Resampling.bilinear, dst_fill=np.nan,
                         src_nodata=np.nan, **common)
        nir = _reproject(np.where(nir == 0, np.nan, nir.astype("float32")),
                         resampling=Resampling.bilinear, dst_fill=np.nan,
                         src_nodata=np.nan, **common)
        st = _reproject(np.where(st == 0, np.nan, st.astype("float32")),
                        resampling=Resampling.bilinear, dst_fill=np.nan,
                        src_nodata=np.nan, **common)
    else:
        red = red.astype("float32")
        nir = nir.astype("float32")
        st = st.astype("float32")

    return {"qa": qa,
            "red": scale_sr_dn(red),
            "nir": scale_sr_dn(nir),
            "st_k": scale_st_dn(st),
            "platform": plat,
            "transform": ref["out_t"],
            "crs": ref["crs"]}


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
    src = _ghsl_src()  # cached handle — reopening per tile refetched headers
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


def _partial_path(cfg: PipelineConfig, year: int, tile: str) -> Path:
    return cfg.out_dir / "checkpoints" / "partials" / f"{year}_{tile}.npz"


# per-worker boundary cache (spawn workers re-import this module)
_REGION_CACHE: dict[str, gpd.GeoDataFrame] = {}


def _load_regions(path_str: str) -> gpd.GeoDataFrame:
    gdf = _REGION_CACHE.get(path_str)
    if gdf is None:
        gdf = gpd.read_file(path_str)
        _REGION_CACHE[path_str] = gdf
    return gdf


def _process_tile_task(cfg: PipelineConfig, year: int, tile: str,
                       scenes: list[dict], region_ids: list[str],
                       boundaries_path: str) -> str:
    """Worker: compute ONE tile-year and atomically write its partial npz.

    The partial file is the skip key (resume = skip existing partials) and
    the unit of merge — one file per tile means parallel workers never
    share mutable state. Merging sums/patches in sorted-partial order
    reproduces the old sequential semantics exactly.
    """
    partial = _partial_path(cfg, year, tile)
    if partial.exists():
        return str(partial)
    comp = compute_tile_year(cfg, scenes, cfg.sensor_offsets_k or {})
    regions = _load_regions(boundaries_path)
    worker_ids = [str(r) for r in regions["region_id"]]
    if worker_ids != region_ids:
        raise RuntimeError(
            f"region order mismatch in worker ({tile}): file changed mid-run")
    regions_crs = (regions.to_crs(comp["crs"])
                   if regions.crs != comp["crs"] else regions)
    valid, lst = comp["valid"], comp["lst_c"]
    passes = [
        _zonal_pass(regions_crs, lst, valid, comp["transform"]),
        _zonal_pass(regions_crs, lst,
                    valid & comp["built"], comp["transform"]),
        _zonal_pass(regions_crs, lst,
                    valid & comp["green"], comp["transform"]),
        _zonal_pass(regions_crs, comp["ndvi"], valid, comp["transform"]),
    ]
    sums = np.zeros((len(region_ids), len(COLUMNS)), dtype="float64")
    for i in range(len(region_ids)):
        for p in range(len(passes)):
            s, c = passes[p][i]
            sums[i, 2 * p] += s
            sums[i, 2 * p + 1] += c

    grid = display_grid(cfg)
    warped = np.full((grid.height, grid.width), np.nan, dtype="float32")
    reproject(lst.astype("float32"), warped,
              src_transform=comp["transform"], src_crs=comp["crs"],
              dst_transform=grid.transform, dst_crs="EPSG:3857",
              src_nodata=np.nan, dst_nodata=np.nan,
              resampling=Resampling.average)
    flat = warped.reshape(-1)
    patch_idx = np.flatnonzero(np.isfinite(flat)).astype("uint32")
    patch_val = flat[patch_idx].astype("float32")

    partial.parent.mkdir(parents=True, exist_ok=True)
    # name must END in .npz: np.savez appends the suffix otherwise and the
    # atomic replace would look for a file that was never written
    tmp = partial.with_name(partial.stem + ".tmp.npz")
    np.savez(tmp, sums=sums, patch_idx=patch_idx, patch_val=patch_val,
             region_ids=np.array(region_ids))
    tmp.replace(partial)  # atomic: readers never see a half-written partial
    return str(partial)


def _task(args: tuple) -> str:
    """Picklable trampoline for ProcessPoolExecutor.map/starmap-free use.

    Any child exception is persisted next to the intended partial so a
    BrokenProcessPool in the parent still leaves a readable cause.
    """
    try:
        return _process_tile_task(*args)
    except BaseException:
        cfg, year, tile = args[0], args[1], args[2]
        fail = _partial_path(cfg, year, tile).with_suffix(".FAILED")
        fail.parent.mkdir(parents=True, exist_ok=True)
        fail.write_text(traceback.format_exc())
        raise  # chained: original cause stays visible under any write error


def _merge_year(cfg: PipelineConfig, year: int, region_ids: list[str],
                grid, expected_tiles: list[str]
                ) -> tuple[np.ndarray, np.ndarray]:
    """Sum partials in sorted order — identical to the old sequential
    accumulate (same order → same float bits → byte-identical CSV)."""
    partials = sorted(_partial_dir(cfg).glob(f"{year}_*.npz"))
    if len(partials) != len(expected_tiles):
        raise RuntimeError(
            f"year {year}: {len(partials)} partials for "
            f"{len(expected_tiles)} expected tiles")
    accum = np.zeros((len(region_ids), len(COLUMNS)), dtype="float64")
    buffer = np.full((grid.height, grid.width), np.nan, dtype="float32")
    flat = buffer.reshape(-1)
    for path in partials:
        data = np.load(path, allow_pickle=False)
        saved = [str(x) for x in data["region_ids"]]
        if saved != region_ids:
            raise RuntimeError(f"region list changed: {path}")
        accum += data["sums"]
        flat[data["patch_idx"]] = data["patch_val"]
    return accum, buffer


def _partial_dir(cfg: PipelineConfig) -> Path:
    return cfg.out_dir / "checkpoints" / "partials"


def compute_tile_year(cfg: PipelineConfig, scenes: list[dict],
                      offsets: dict[str, float], *,
                      with_platform_means: bool = False) -> dict:
    """Composite one (tile, year)'s scenes → arrays (+ optional platform means).

    Shared by run_accumulate and calibrate_offsets. Every scene is placed
    on ONE reference grid: the common AOI∩footprint region (WGS84
    intersection) rendered on the first scene's grid, further clipped to
    every same-grid scene's window. Same-grid scenes read natively;
    mis-gridded scenes are resampled onto it (see _read_scene_aligned).

    `with_platform_means` costs two extra full-tile median passes — only
    calibrate_offsets (a one-off helper) needs it, never the hot path.
    """
    metas = [_scene_meta(cfg, item) for item in scenes]
    ref_meta = metas[0]

    # common ground footprint across all scenes
    w, s, e, n = metas[0]["bounds4326"]
    for m in metas[1:]:
        w2, s2, e2, n2 = m["bounds4326"]
        w, s, e, n = max(w, w2), max(s, s2), min(e, e2), min(n, n2)
    if not (w < e and s < n):
        raise RuntimeError(
            f"scene footprints do not overlap inside the AOI "
            f"(first: {scenes[0]['id']})")
    common_ref = transform_bounds("EPSG:4326", ref_meta["crs"],
                                  w, s, e, n, densify_pts=21)
    ref_win = window_from_bounds(*common_ref, transform=ref_meta["grid_t"])
    ref_win = ref_win.round_offsets(op="floor").round_lengths(op="ceil")
    # same-grid scenes must all be able to read this window natively
    for m in metas:
        if m["crs"] == ref_meta["crs"] and m["grid_t"] == ref_meta["grid_t"]:
            ref_win = ref_win.intersection(m["aoi_win"])
    if ref_win.width <= 0 or ref_win.height <= 0:
        raise RuntimeError(
            f"empty reference window for tile-year {scenes[0]['id']}")

    ref = {
        "aoi_win": ref_win,
        "aoi_t": win_transform(ref_win, ref_meta["grid_t"]),
        "out_t": win_transform(ref_win, ref_meta["grid_t"]),
        "grid_t": ref_meta["grid_t"],
        "crs": ref_meta["crs"],
    }
    reads = [_read_scene_aligned(m, ref) for m in metas]

    valid = np.logical_and.reduce([qa_mask(r["qa"]) for r in reads])

    # per-platform composite means (calibrate_offsets only) — runs before
    # QA is dropped, since it needs the per-scene masks
    per_platform: dict[str, float] = {}
    if with_platform_means:
        for plat in sorted({r["platform"] for r in reads}):
            subset = [r for r in reads if r["platform"] == plat]
            plat_valid = np.logical_and.reduce(
                [qa_mask(r["qa"]) for r in subset])
            st_plat = _median(
                [r["st_k"] + offsets.get(r["platform"], 0.0) for r in subset],
                plat_valid,
            ) - 273.15
            if np.isfinite(st_plat).any():
                per_platform[plat] = float(np.nanmean(st_plat))

    # QA is dead after the masks — free ~100 MB/scene early (worker peak
    # memory is what the background-reaper/OOM kills on big tiles)
    for r in reads:
        r.pop("qa", None)

    red_c = _median([r["red"] for r in reads], valid)
    nir_c = _median([r["nir"] for r in reads], valid)
    st_c = _median(
        [r["st_k"] + offsets.get(r["platform"], 0.0) for r in reads], valid)

    denom = nir_c + red_c
    ndvi = np.where(np.abs(denom) > 1e-6, (nir_c - red_c) / denom, np.nan)
    lst_c = st_c - 273.15

    transform = reads[0]["transform"]
    crs = reads[0]["crs"]
    del reads, metas  # per-scene bands no longer needed (~1.7 GB on big tiles)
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

    _partial_dir(cfg).mkdir(parents=True, exist_ok=True)
    (cfg.out_dir / "display").mkdir(parents=True, exist_ok=True)

    # build the (year, tile) task list, skipping tiles whose partial exists
    tasks: list[tuple] = []
    expected: dict[int, list[str]] = {}
    for year in cfg.years:
        year_tiles = sorted(
            tile for tile, years in selected["tile_years"].items()
            if str(year) in years)
        expected[year] = year_tiles
        for tile in year_tiles:
            if _partial_path(cfg, year, tile).exists():
                continue
            entry = selected["tile_years"][tile][str(year)]
            scenes = [items[sid] for sid in entry["scenes"]]
            tasks.append((cfg, year, tile, scenes, region_ids, boundaries))

    if tasks:
        if cfg.workers > 1 and len(tasks) > 1:
            # spawn (not fork): workers import GDAL-backed libs fresh, no
            # inherited handles; each worker opens GHSL/boundaries lazily
            with ProcessPoolExecutor(
                    max_workers=min(cfg.workers, len(tasks)),
                    mp_context=get_context("spawn")) as pool:
                for _ in pool.map(_task, tasks):
                    pass
        else:
            for args in tasks:
                _task(args)

    # merge partials per year (sorted order == old sequential order)
    rows = []
    for year in cfg.years:
        accum, buffer = _merge_year(cfg, year, region_ids, grid,
                                    expected[year])
        np.save(cfg.out_dir / "display" / f"{year}.npy", buffer)
        for i, rid in enumerate(region_ids):
            row = {"region_id": rid, "year": year}
            row.update({c: accum[i, j] for j, c in enumerate(COLUMNS)})
            rows.append(row)

    out = cfg.out_dir / "analysis_table.csv"
    pd.DataFrame(rows, columns=["region_id", "year", *COLUMNS]).to_csv(
        out, index=False)
    return out
