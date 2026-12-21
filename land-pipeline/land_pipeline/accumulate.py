"""Stage 3: accumulate — streaming mask/composite/LST → zonal sums + buffers.

Per (tile, year) from selected_scenes.json: read the scene windows, union
mask, median-composite, LST (C2 L2 ST band is already USGS LST — Option A,
no pylandtemp), classify built/green, accumulate per-governorate sum/count
via rasterstats, resample into the year's display buffer, checkpoint.

State is a PER-TILE PARTIAL (`checkpoints/partials/<year>_<tile>.npz`):
each worker processes one tile-year and atomically writes its own partial
(the partial is the skip/resume key — resume = skip existing partials);
merging sums/patches runs in sorted-partial order, so workers never share
mutable state. A partial also carries a scene-set fingerprint: resume must
not mix scene sets.

Disk budget (D7/D11): the full 30 m country grid is never written; only
partials (O(regions) per tile-year), display buffers (~16 MB/year) and
checkpoints live under out/.
"""

from __future__ import annotations

import json
import os
import sys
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
from affine import Affine
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window
from rasterio.windows import bounds as win_bounds
from rasterio.windows import from_bounds as window_from_bounds
from rasterio.windows import transform as win_transform

from land_pipeline.boundaries import ensure_boundaries
from land_pipeline.config import PipelineConfig
from land_pipeline.grid import MERCATOR, display_grid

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
# SR/NDVI read decimation for the green mask (~90 m) — LST stays full
# resolution; matches the GHSL built mask's scale (memory-wave ruling)
SR_DECIM = 3
# Option-A strip chunking: row-bands of CHUNK_ROWS (must stay divisible by
# SR_DECIM so low-res slices align) with HALO_ROWS of overlap feeding the
# display reprojection's resampling support — see compute_tile_year.
CHUNK_ROWS = 2040
HALO_ROWS = 16
COLUMNS = ["sum_c", "count_c", "sum_built_c", "count_built_c",
           "sum_green_c", "count_green_c", "sum_ndvi", "count_ndvi"]


def scale_st_dn(dn: np.ndarray) -> np.ndarray:
    """Raw thermal DN → Kelvin (C2 L2 ST scale constants), float32 end to end.

    An f64 intermediate doubles peak memory on full-tile arrays (~220 MB
    per layer); f32 precision loss (≈1e-4 K) is far below every threshold
    this pipeline uses.
    """
    return (dn.astype("float32", copy=False) * np.float32(ST_SCALE)
            + np.float32(ST_OFFSET))


def scale_sr_dn(dn: np.ndarray) -> np.ndarray:
    """Raw SR DN → surface reflectance, float32 end to end (same reasoning)."""
    return (dn.astype("float32", copy=False) * np.float32(SR_SCALE)
            + np.float32(SR_OFFSET))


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


# GDAL /vsicurl resilience — set before any dataset open (driver config is
# read lazily). Without READDIR_ON_OPEN, GDAL probes for sidecars over HTTP
# and Azure's error pages confused the format detector ("not recognized as
# being in a supported file format" under 7-worker throttling); HTTP retries
# at the driver level absorb transient 429/503 from the hammering.
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "60")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "5")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "3")


def _open(href: str):
    """rasterio.open with the URL in the error and cloud-friendly retries.

    Real runs hit Azure 409/throttle/format-poisoned responses; each retry
    re-signs (fresh SAS) with exponential-ish backoff (6 attempts, ~50s —
    Azure throttles under our parallel load for longer than3 quick tries).
    Local fixture paths pass through after one attempt.
    """
    last: Exception | None = None
    for attempt in range(6):
        try:
            return rasterio.open(_signed(href))
        except Exception as exc:  # noqa: BLE001 - retried then re-raised loud
            last = exc
            if attempt < 5:
                time.sleep(min(2 ** attempt, 20))
    raise RuntimeError(
        f"failed to open after 6 attempts: {href} | last error: {last!r}"
    ) from last


def _median_inplace(stack: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """NaN-median over axis 0, MUTATING `stack` (caller must not reuse it).

    `overwrite_input=True` avoids a second (k,h,w) copy — on ~55 Mpx tiles
    that duplicate is ~1 GB of transient peak per median call, which is
    what pushed workers over the OOM line.
    """
    np.copyto(stack, np.nan, where=~valid)
    with warnings.catch_warnings():
        # all-invalid columns legitimately yield "Mean of empty slice"
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(stack, axis=0, overwrite_input=True)


def _aoi_window(src: rasterio.DatasetReader, aoi_wgs84: tuple) -> Window:
    w, s, e, n = aoi_wgs84
    tw = transform_bounds("EPSG:4326", src.crs, w, s, e, n, densify_pts=21)
    win = window_from_bounds(*tw, transform=src.transform)
    win = win.round_offsets(op="floor").round_lengths(op="ceil")
    full = Window(0, 0, src.width, src.height)
    return win.intersection(full)


def _scene_usable(item: dict) -> tuple[bool, str]:
    """Validate that every band file this pipeline reads is actually openable.

    Upstream (USGS→Azure mirror) serves SOME blobs as HTML error pages
    wearing TIFF headers — e.g. LE07_L2SP_162038_20220806 SR_B3, verified
    2026-12-13: 206 + image/tiff metadata + `<!DOCTYPE html>` payload.
    GDAL rightly rejects them; we drop the scene instead of failing the
    tile (median over fewer valid scenes is honest; zero scenes is loud).
    """
    assets = item["assets"]
    keys = ["qa_pixel", "red", "nir08", thermal_key(item["platform"])]
    for key in keys:
        try:
            with _open(assets[key]):
                pass  # header read is enough to detect non-TIFF payloads
        except Exception as exc:  # noqa: BLE001 — any open failure = unusable
            return False, f"{key}: {exc}"
    return True, ""


def _scene_meta(cfg: PipelineConfig, item: dict) -> dict:
    """Per-scene window/grid facts (one QA open each)."""
    with _open(item["assets"]["qa_pixel"]) as src:
        aoi_win = _aoi_window(src, cfg.aoi_bbox)
        grid_t = src.transform
        crs = src.crs
    aoi_t = win_transform(aoi_win, grid_t)
    # bounds must pair DATASET-space offsets with the DATASET transform —
    # pairing aoi_win with the already-shifted aoi_t applied the window
    # offset twice, corrupting bounds4326 for every edge scene (row_off>0)
    # and making ref_win disjoint from aoi_win (the p167r037 WindowError)
    b = win_bounds(aoi_win, grid_t)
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


def _is_native(meta: dict, ref: dict) -> bool:
    return meta["crs"] == ref["crs"] and meta["grid_t"] == ref["grid_t"]


def _read_qa(meta: dict, ref: dict) -> np.ndarray:
    """Full-res QA for one scene on ref's grid (nearest — bit flags)."""
    assets = meta["item"]["assets"]
    native = _is_native(meta, ref)
    win = ref["aoi_win"] if native else meta["aoi_win"]
    with _open(assets["qa_pixel"]) as src:
        qa = src.read(1, window=win)
    if native:
        return qa.astype("uint16", copy=False)
    return _reproject(
        qa.astype("uint16"), src_t=meta["aoi_t"], src_crs=meta["crs"],
        dst_t=ref["out_t"], dst_crs=ref["crs"],
        shape=(ref["aoi_win"].height, ref["aoi_win"].width),
        resampling=Resampling.nearest, dst_fill=np.uint16(0xFFFF))


def _read_st_layer(meta: dict, ref: dict, row_slice: slice) -> np.ndarray:
    """Scaled thermal rows `row_slice` of ref's window (f32, NaN where DN0).

    Row-sliced so a tile-year never holds more than one strip's stack in
    memory (the Option-A chunking design; results are per-pixel so strip
    partitioning is exact). Native scenes read the strip directly;
    mis-gridded scenes map the strip's ground bounds into their own grid.
    """
    assets = meta["item"]["assets"]
    key = thermal_key(meta["item"]["platform"])
    native = _is_native(meta, ref)
    e0, e1 = row_slice.start, row_slice.stop

    if native:
        win = Window(ref["aoi_win"].col_off, ref["aoi_win"].row_off + e0,
                     ref["aoi_win"].width, e1 - e0)
        with _open(assets[key]) as src:
            st = src.read(1, window=win)
        st = st.astype("float32")  # promote BEFORE the NaN mask — np.where
        # with a python-float NaN promotes uint16 → float64 (numpy 2.5.5)
        return scale_st_dn(np.where(st == 0, np.float32("nan"), st))

    strip_bounds = win_bounds(Window(0, e0, ref["aoi_win"].width, e1 - e0),
                              ref["out_t"])
    b4326 = transform_bounds(ref["crs"], "EPSG:4326", *strip_bounds,
                             densify_pts=21)
    tw = transform_bounds("EPSG:4326", meta["crs"], *b4326, densify_pts=21)
    with _open(assets[key]) as src:
        win = window_from_bounds(*tw, transform=src.transform)
        win = win.round_offsets(op="floor").round_lengths(op="ceil")
        win = win.intersection(Window(0, 0, src.width, src.height))
        if win.width <= 0 or win.height <= 0:
            raise RuntimeError(
                f"strip [{e0}:{e1}] outside scene {meta['item']['id']}")
        st = src.read(1, window=win)
        src_t = src.window_transform(win)
        src_crs = src.crs
    st = st.astype("float32")
    st = np.where(st == 0, np.float32("nan"), st)
    dst_t = ref["out_t"] @ Affine.translation(0, e0)
    st = _reproject(st, src_t=src_t, src_crs=src_crs, dst_t=dst_t,
                    dst_crs=ref["crs"], shape=(e1 - e0, ref["aoi_win"].width),
                    resampling=Resampling.bilinear, dst_fill=np.nan,
                    src_nodata=np.nan)
    return scale_st_dn(st)


def _read_sr_pair(meta: dict, ref: dict, factor: int
                  ) -> tuple[np.ndarray, np.ndarray]:
    """(red, nir) at 1/factor resolution, scaled f32, NaN where DN==0.

    The green/NDVI mask runs at GHSL's scale anyway (~100 m) — full-res
    SR reads were ~1.7 GB per tile-year of pure waste (memory-wave
    ruling). Native reads use GDAL overview decimation (out_shape);
    mis-gridded scenes reproject onto the factor-scaled ref transform.
    """
    assets = meta["item"]["assets"]
    native = _is_native(meta, ref)
    h, w = ref["aoi_win"].height, ref["aoi_win"].width
    out_shape = ((h + factor - 1) // factor, (w + factor - 1) // factor)

    def band(key: str) -> np.ndarray:
        if native:
            with _open(assets[key]) as src:
                raw = src.read(1, window=ref["aoi_win"], out_shape=out_shape)
            raw = raw.astype("float32")
            return scale_sr_dn(np.where(raw == 0, np.float32("nan"), raw))
        with _open(assets[key]) as src:
            raw = src.read(1, window=meta["aoi_win"])
        raw = raw.astype("float32")
        dst_t = ref["out_t"] @ Affine(factor, 0, 0, 0, factor, 0)
        arr = _reproject(np.where(raw == 0, np.float32("nan"), raw),
                         src_t=meta["aoi_t"], src_crs=meta["crs"],
                         dst_t=dst_t, dst_crs=ref["crs"], shape=out_shape,
                         resampling=Resampling.bilinear, dst_fill=np.nan,
                         src_nodata=np.nan)
        return scale_sr_dn(arr)

    return band("red"), band("nir08")


def _repeat_up(arr: np.ndarray, factor: int, h: int, w: int) -> np.ndarray:
    """Nearest upsample by integer factor, cropped to (h, w) — origin-aligned
    with the [::factor] stride sampling used for the low-res valid mask."""
    up = np.repeat(np.repeat(arr, factor, axis=0), factor, axis=1)
    return up[:h, :w]


def _built_on_grid(cfg: PipelineConfig, shape: tuple[int, int], transform,
                   crs, bounds4326: tuple) -> np.ndarray:
    """Built-up surface fraction on the tile grid (nan where unknown).

    `bounds4326` is the TILE's ground footprint — windowing GHSL to the
    whole AOI instead cost a ~1.7GB country-sized read (+NaN copy) per
    tile per worker and was the last OOM source at workers=3.

    Config override (tests) is read directly; production does a windowed
    range-read of the verified GHSL COG (bucket jrc-ghsl, R2023A/E2025).
    """
    height, width = shape
    if cfg.built_mask_path is not None:
        with rasterio.open(cfg.built_mask_path) as src:
            if src.transform == transform and src.crs == crs:
                # same grid: slice the requested strip (transform equality
                # means the caller's origin is the fixture's origin —
                # returning the FULL array broke multi-strip shapes)
                return src.read(1).astype("float32")[:height, :width]
            dst = np.full(shape, np.nan, dtype="float32")
            reproject(src.read(1).astype("float32"), dst,
                      src_transform=src.transform, src_crs=src.crs,
                      dst_transform=transform, dst_crs=crs,
                      src_nodata=np.nan, dst_nodata=np.nan,
                      resampling=Resampling.nearest)
            return dst
    src = _ghsl_src()  # cached handle — reopening per tile refetched headers
    tw = transform_bounds("EPSG:4326", src.crs, *bounds4326, densify_pts=21)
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


def _clip_regions_for_window(regions: gpd.GeoDataFrame, transform,
                             height: int, width: int
                             ) -> tuple[gpd.GeoDataFrame, list[int]]:
    """Subset + CLIP regions to a pixel window, keeping original positions.

    rasterstats' boundless_array allocates each feature's FULL pixel-window
    bounds unclipped — a governorate whose bbox spans most of KSA in the
    tile's grid meant a ~9.5GB allocation per feature (the repeated spike
    that OOM-killed pool workers; faulthandler caught it in
    rasterstats/io.py:299). Intersecting geometries with the window first
    rasterizes to the identical pixels (full-geom ∩ window == clipped-geom
    on the window grid) while keeping every allocation ≤ window size.
    """
    from shapely.geometry import box

    bounds = win_bounds(Window(0, 0, width, height), transform)
    clip_box = box(*bounds)
    inter = regions.geometry.intersection(clip_box)  # vectorized (shapely 2)
    keep = ~inter.is_empty
    sub = regions.loc[keep].copy()
    sub.geometry = inter[keep]
    positions = [int(i) for i in np.flatnonzero(keep.to_numpy())]
    return sub, positions


def _zonal_pass(regions: gpd.GeoDataFrame, values: np.ndarray,
                valid: np.ndarray, transform) -> list[tuple[float, int]]:
    # float64: f32 strip sums carry ~1e-8 relative rounding noise that
    # breaks strip-vs-full invariance (and f64 costs only a transient
    # strip-sized copy); mean precision improves either way
    filled = np.where(valid & np.isfinite(values), values, NODATA
                      ).astype("float64")
    stats = rasterstats.zonal_stats(regions, filled, affine=transform,
                                    stats=["sum", "count"], nodata=NODATA)
    return [(float(s.get("sum") or 0.0), int(s.get("count") or 0)) for s in stats]


def _partial_path(cfg: PipelineConfig, year: int, tile: str) -> Path:
    return cfg.out_dir / "checkpoints" / "partials" / f"{year}_{tile}.npz"


def _verify_partial_scenes(path: Path, scene_ids: list[str]) -> None:
    """Resume must not mix scene sets (review Important #6): each partial
    carries a fingerprint of the scene ids that produced it; a changed
    selection (e.g. cap or cloud threshold) must fail loudly instead of
    silently merging old and new composites."""
    try:
        with np.load(path, allow_pickle=False) as data:
            stored = sorted(str(x) for x in data["scenes"])
    except (KeyError, OSError, ValueError) as exc:
        raise RuntimeError(
            f"partial {path.name} has no scene fingerprint — delete "
            f"{path.parent} to reprocess") from exc
    if stored != sorted(scene_ids):
        raise RuntimeError(
            f"partial {path.name} was built from a different scene set "
            f"({len(stored)} vs {len(scene_ids)} scenes) — delete "
            f"{path.parent} to reprocess")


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
    """Worker: process ONE tile-year and atomically write its partial npz.

    The partial file is the skip key (resume = skip existing partials) and
    the unit of merge — one file per tile means parallel workers never
    share mutable state. Merging sums/patches in sorted-partial order
    reproduces sequential semantics exactly. All heavy work (strip-chunked
    medians, zonal, display paint) now lives inside compute_tile_year.
    """
    partial = _partial_path(cfg, year, tile)
    if partial.exists():
        return str(partial)
    comp = compute_tile_year(cfg, scenes, cfg.sensor_offsets_k or {})
    if comp["region_ids"] != region_ids:
        raise RuntimeError(
            f"region order mismatch in worker ({tile}): file changed mid-run")

    partial.parent.mkdir(parents=True, exist_ok=True)
    # name must END in .npz: np.savez appends the suffix otherwise and the
    # atomic replace would look for a file that was never written
    tmp = partial.with_name(partial.stem + ".tmp.npz")
    np.savez(tmp, sums=comp["sums"], patch_idx=comp["patch_idx"],
             patch_val=comp["patch_val"],
             region_ids=np.array(comp["region_ids"]),
             scenes=np.array(sorted(s["id"] for s in scenes)))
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
    expected_names = {f"{year}_{t}.npz" for t in expected_tiles}
    actual_names = {p.name for p in partials}
    if actual_names != expected_names:
        raise RuntimeError(
            f"year {year}: partial set mismatch — missing "
            f"{sorted(expected_names - actual_names)[:5]}, extra "
            f"{sorted(actual_names - expected_names)[:5]}")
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


def _paint_display(display: np.ndarray, grid, lst_ext: np.ndarray,
                   src_t, crs) -> None:
    """Warp one halo-extended strip into the display buffer.

    Every strip (and the single-strip case) warps with dst_transform =
    grid.transform DIRECTLY — composing a per-strip window transform made
    sub-pixel source selection drift between strip layouts (0.83°C
    neighbor-swaps in test_chunk_invariance). The warp targets a fresh
    full-size temp (uncovered pixels become nan there — GDAL writes 0 for
    uncovered dst when no dst_nodata is given, verified), then finite
    values merge into the master buffer: a later strip's full-support
    computation overwrites an earlier strip's partial-support seam edge
    (HALO_ROWS ≥ the dst pixel's src support), and nan never clobbers a
    previously painted value.
    """
    tmp = np.full(display.shape, np.nan, dtype="float32")
    reproject(lst_ext, tmp, src_transform=src_t, src_crs=crs,
              dst_transform=grid.transform, dst_crs=MERCATOR,
              src_nodata=np.nan, dst_nodata=np.nan,
              resampling=Resampling.average)
    np.copyto(display, tmp, where=np.isfinite(tmp))


def compute_tile_year(cfg: PipelineConfig, scenes: list[dict],
                      offsets: dict[str, float], *,
                      with_platform_means: bool = False) -> dict:
    """Process one tile-year STRIP-CHUNKED → partial-ready sums + patch.

    Option-A design: every operation is per-pixel (mask, median, NDVI,
    nearest-upsample) or per-region-sum (zonal), so row-strips of
    CHUNK_ROWS — with HALO_ROWS feeding the display warp's support — give
    EXACTLY the whole-window result (proven by test_chunk_invariance).
    Peak worker memory drops to ~1 GB, which is what makes workers=7 fit.

    Scenes share ONE reference grid: the common AOI∩footprint region on
    the first scene's grid, clipped to every same-grid scene's window;
    same-grid scenes read natively, mis-gridded ones are resampled.

    Returns the partial-npz contract: sums (regions×8), sparse display
    patch, region_ids, and per_platform_means (calibrate-only).
    """
    # drop scenes whose band files are corrupt upstream (see _scene_usable)
    usable: list[dict] = []
    for item in scenes:
        ok, why = _scene_usable(item)
        if ok:
            usable.append(item)
        else:
            print(f"land_pipeline: dropping corrupt scene {item['id']} — {why}",
                  file=sys.stderr, flush=True)
    if not usable:
        raise RuntimeError(
            f"no usable scenes for tile-year (all corrupt upstream): "
            f"{[s['id'] for s in scenes]}")
    scenes = usable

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

    # ---- Phase A: QA streamed one scene at a time → union mask ----------
    valid: np.ndarray | None = None
    qa_keep: list[np.ndarray] | None = [] if with_platform_means else None
    for m in metas:
        mask = qa_mask(_read_qa(m, ref))
        valid = mask if valid is None else (valid & mask)
        if qa_keep is not None:
            qa_keep.append(mask)  # full-window bools, small
    if valid is None:
        raise RuntimeError("compute_tile_year called with no scenes")

    k = len(metas)
    platforms = [m["item"]["platform"] for m in metas]
    factor = SR_DECIM
    H, W = int(ref_win.height), int(ref_win.width)

    # ---- low-res SR medians for the NDVI/green mask (full, but small) --
    valid_low = valid[::factor, ::factor]
    red_stack = np.empty((k,) + valid_low.shape, dtype=np.float32)
    nir_stack = np.empty_like(red_stack)
    for i, m in enumerate(metas):
        red_low, nir_low = _read_sr_pair(m, ref, factor)
        red_stack[i] = red_low
        nir_stack[i] = nir_low
    red_c = _median_inplace(red_stack, valid_low)
    nir_c = _median_inplace(nir_stack, valid_low)
    del red_stack, nir_stack
    denom = nir_c + red_c
    ndvi_low = np.where(np.abs(denom) > 1e-6, (nir_c - red_c) / denom,
                        np.float32("nan"))
    del red_c, nir_c

    # ---- regions (cached) + running accumulators ------------------------
    regions = _load_regions(str(ensure_boundaries(cfg)))
    region_ids = [str(r) for r in regions["region_id"]]
    regions_crs = (regions.to_crs(ref["crs"])
                   if regions.crs != ref["crs"] else regions)
    sums = np.zeros((len(region_ids), len(COLUMNS)), dtype="float64")
    grid = display_grid(cfg)
    display = np.full((grid.height, grid.width), np.nan, dtype="float32")

    plat_idx: dict[str, list[int]] = {}
    if with_platform_means:
        for i, p in enumerate(platforms):
            plat_idx.setdefault(p, []).append(i)
    plat_acc: dict[str, list[float]] = {p: [0.0, 0.0] for p in plat_idx}

    transform = ref["out_t"]
    crs = ref["crs"]

    # ---- strip loop ------------------------------------------------------
    for r0 in range(0, H, CHUNK_ROWS):
        r1 = min(r0 + CHUNK_ROWS, H)
        e0, e1 = max(0, r0 - HALO_ROWS), min(H, r1 + HALO_ROWS)

        stack = np.empty((k, e1 - e0, W), dtype=np.float32)
        for i, m in enumerate(metas):
            off = np.float32(offsets.get(platforms[i], 0.0))
            stack[i] = _read_st_layer(m, ref, slice(e0, e1)) + off

        if with_platform_means:
            # platform composite per pixel → accumulate CORE rows only
            # (halo rows would double-count across neighbouring strips)
            for p, idx in plat_idx.items():
                sub_valid = np.logical_and.reduce([qa_keep[j] for j in idx])
                sub = _median_inplace(stack[idx].copy(), sub_valid[e0:e1])
                sub = sub - np.float32(273.15)
                core = sub[r0 - e0: r1 - e0]
                fin = np.isfinite(core) & sub_valid[r0:r1]
                if fin.any():
                    plat_acc[p][0] += float(core[fin].sum())
                    plat_acc[p][1] += int(fin.sum())

        lst_ext = _median_inplace(stack, valid[e0:e1])
        np.subtract(lst_ext, np.float32(273.15), out=lst_ext)
        del stack
        core_off = r0 - e0
        lst_core = lst_ext[core_off: core_off + (r1 - r0)]
        valid_core = valid[r0:r1]

        r0f = r0 // factor
        r1f = (r1 + factor - 1) // factor
        ndvi_core = _repeat_up(ndvi_low[r0f:r1f], factor, r1 - r0, W)
        green_core = np.isfinite(ndvi_core) & (ndvi_core >= cfg.green_ndvi_min)

        t_core = transform @ Affine.translation(0, r0)
        core_b = win_bounds(Window(0, 0, r1 - r0, W), t_core)
        core_b4326 = transform_bounds(crs, "EPSG:4326", *core_b,
                                      densify_pts=21)
        built_core = _built_on_grid(cfg, (r1 - r0, W), t_core, crs,
                                    core_b4326)
        built_core = np.isfinite(built_core) & (built_core >= cfg.built_threshold)

        sub_regions, sub_pos = _clip_regions_for_window(
            regions_crs, t_core, r1 - r0, W)
        if sub_pos:
            # strips over sea/neighbouring-country parts of the AOI bbox
            # intersect NO KSA governorate — empty subset contributes
            # nothing (rasterstats raises on zero features)
            passes = [
                _zonal_pass(sub_regions, lst_core, valid_core, t_core),
                _zonal_pass(sub_regions, lst_core,
                            valid_core & built_core, t_core),
                _zonal_pass(sub_regions, lst_core,
                            valid_core & green_core, t_core),
                _zonal_pass(sub_regions, ndvi_core, valid_core, t_core),
            ]
            # scatter back to original region order (excluded regions keep
            # zeros — no pixels in this window, same as rasterstats gave)
            for pos, orig in enumerate(sub_pos):
                for p_i in range(len(passes)):
                    s_v, c_v = passes[p_i][pos]
                    sums[orig, 2 * p_i] += s_v
                    sums[orig, 2 * p_i + 1] += c_v

        _paint_display(display, grid, lst_ext,
                       transform @ Affine.translation(0, e0), crs)
        del lst_ext, lst_core, ndvi_core, green_core, built_core

    flat = display.reshape(-1)
    patch_idx = np.flatnonzero(np.isfinite(flat)).astype("uint32")
    patch_val = flat[patch_idx].astype("float32")

    per_platform = ({p: (s / c if c else float("nan"))
                     for p, (s, c) in plat_acc.items()}
                    if with_platform_means else {})
    return {
        "sums": sums,
        "patch_idx": patch_idx,
        "patch_val": patch_val,
        "region_ids": region_ids,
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
            entry = selected["tile_years"][tile][str(year)]
            scenes = [items[sid] for sid in entry["scenes"]]
            partial = _partial_path(cfg, year, tile)
            if partial.exists():
                _verify_partial_scenes(
                    partial, [s["id"] for s in scenes])
                continue
            tasks.append((cfg, year, tile, scenes, region_ids, boundaries))

    if tasks:
        if cfg.workers > 1 and len(tasks) > 1:
            # fork (not spawn):7 spawn children re-importing the geospatial
            # stack cost ~1.2GB EACH up front — the measured 14.3GB OOM at
            # launch. Fork inherits the parent's imports copy-on-write; the
            # parent holds no open GDAL/rasterio handles at fork time (GHSL
            # and boundaries open lazily INSIDE children), so COW is safe.
            with ProcessPoolExecutor(
                    max_workers=min(cfg.workers, len(tasks)),
                    mp_context=get_context("fork")) as pool:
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
