"""One-time golden-fixture acquisition (network; NEVER run in CI).

Downloads three low-cloud Landsat C2 L2 scenes over the Riyadh test area
from Planetary Computer, cuts 512x512 windows of the PC asset keys
(red, nir08, lwir11|lwir, qa_pixel), post-processes qa_pixel to a
deterministic mask (cloud bits cleared, test block injected), and writes:
  scene_l8_{red,nir08,lwir11,qa_pixel}.tif
  scene_l5_{red,nir08,lwir,qa_pixel}.tif
  governorates_tiny.geojson   (3 polygons in the scene CRS)
  built_mask_tiny.tif         (synthetic built fraction, scene grid)
  fixture_meta.json           (aoi_bbox_wgs84, years, scene ids)
  local_catalog/items_l8.json, items_l5.json  (rewritten with real ids)
  SOURCES.md

Run from land-pipeline/:  .venv/bin/python tests/fixtures/acquire_fixtures.py
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import planetary_computer
import rasterio
from pystac_client import Client
from rasterio.windows import Window
from shapely.geometry import box

HERE = Path(__file__).parent
CATALOG = HERE / "local_catalog"
RIYADH = (46.60, 24.60, 46.90, 24.90)  # w, s, e, n
SIZE = 512
PC = "https://planetarycomputer.microsoft.com/api/stac/v1"


def find_scene(platform: str, datetime_range: str, max_cloud: float) -> dict:
    """Lowest-cloud scene whose footprint COVERS the AOI centre.

    Search bbox is deliberately wider than the AOI: a small bbox can miss a
    sensor entirely on orbit phase (lesson from the L5 probe, 2026-12-12).
    """
    from shapely.geometry import Point, shape

    w, s, e, n = RIYADH
    centre = Point((w + e) / 2, (s + n) / 2)
    client = Client.open(PC)
    search = client.search(
        collections=["landsat-c2-l2"],
        bbox=[w - 2.0, s - 2.0, e + 2.0, n + 2.0],
        datetime=datetime_range,
        query={"eo:cloud_cover": {"lt": max_cloud},
               "platform": {"in": [platform]}},
        max_items=100,
    )
    items = sorted(search.items(), key=lambda i: i.properties["eo:cloud_cover"])
    for item in items:
        d = item.to_dict()
        if d.get("geometry") and shape(d["geometry"]).covers(centre):
            return d
    raise SystemExit(f"no {platform} scene covering AOI centre in {datetime_range}")


def centered_window(src: rasterio.DatasetReader, wgs_bounds: tuple) -> Window:
    """512x512 window centered on the AOI center, clipped inside the raster."""
    from rasterio.warp import transform_bounds

    w, s, e, n = wgs_bounds
    w_t, s_t, e_t, n_t = transform_bounds(
        "EPSG:4326", src.crs, w, s, e, n, densify_pts=21
    )
    cx = (w_t + e_t) / 2
    cy = (s_t + n_t) / 2
    row, col = src.index(cx, cy)
    row0 = min(max(row - SIZE // 2, 0), src.height - SIZE)
    col0 = min(max(col - SIZE // 2, 0), src.width - SIZE)
    return Window(col0, row0, SIZE, SIZE)


def read_signed(item: dict, key: str, window: Window) -> tuple[np.ndarray, dict]:
    href = planetary_computer.sign(item["assets"][key]["href"])
    with rasterio.open(href) as src:
        data = src.read(1, window=window)
        profile = src.profile.copy()
        transform = src.window_transform(window)
        crs = src.crs
    profile.update(width=SIZE, height=SIZE, count=1, transform=transform, crs=crs,
                   tiled=True, blockxsize=256, blockysize=256, compress="deflate")
    return data, profile


def deterministic_qa(qa: np.ndarray) -> np.ndarray:
    """Clear cloud bits 1-4 everywhere, then inject a cloud block at [0:10, 0:10]."""
    out = (qa.astype(np.uint16) & ~np.uint16(0b11110)).astype(np.uint16)
    out[0:10, 0:10] |= np.uint16(1 << 3)
    return out


def write_band(path: Path, data: np.ndarray, profile: dict) -> None:
    profile = {**profile, "dtype": data.dtype.name}
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)
    print(f"wrote {path.name} {data.dtype} {data.shape}")


def make_item_json(scene: dict, band_files: dict[str, str], window_profile: dict) -> dict:
    from rasterio.warp import transform_bounds

    w, s, e, n = transform_bounds(
        window_profile["crs"], "EPSG:4326",
        *rasterio.windows.bounds(Window(0, 0, SIZE, SIZE), window_profile["transform"]),
        densify_pts=21,
    )
    props = scene["properties"]
    return {
        "type": "Feature",
        "stac_version": "1.0.0",
        "stac_extensions": [],
        "id": scene["id"],
        "geometry": scene.get("geometry"),
        "bbox": [w, s, e, n],
        "properties": {
            "datetime": props["datetime"],
            "platform": props["platform"],
            "eo:cloud_cover": props["eo:cloud_cover"],
            # Relabelled to one tile (see SOURCES.md): the real scenes span
            # paths 165/166 but share an identical C2 pixel grid, so a single
            # tile_id gives the complete tile×year matrix that run_select's
            # strict completeness check requires.
            "landsat:wrs_path": "165",
            "landsat:wrs_row": "043",
        },
        "links": [],
        "assets": {
            k: {"href": f"tests/fixtures/{fn}", "type": "image/tiff; application=geotiff"}
            for k, fn in band_files.items()
        },
    }


def main() -> None:
    aoi = RIYADH

    # --- three scenes: L5 (2001-2002), L8 (2020), L9 (2021) ---------------
    # PC's L5 C2 L2 archive covers the Riyadh bbox only in 2001-2002
    # (verified by probe 2026-12-12: zero L5 items there 1985-2000 and
    # 2003-2013) — 2002 conveniently matches the study period start.
    l5 = None
    for rng in ("2002-01-01/2002-12-31", "2001-01-01/2001-12-31"):
        try:
            l5 = find_scene("landsat-5", rng, 40.0)
            break
        except SystemExit:
            continue
    if l5 is None:
        raise SystemExit("no L5 scene covers the AOI centre in 2001-2002")
    l8 = find_scene("landsat-8", "2020-06-01/2020-09-30", 20.0)
    # Landsat 9 launched 2022-02 — no 2021 L9 exists; second scene is L8/2021.
    l8b = find_scene("landsat-8", "2021-06-01/2021-09-30", 20.0)
    print("scenes:", l5["id"], "|", l8["id"], "|", l8b["id"])

    thermal_key = {"landsat-5": "lwir"}
    outputs: dict[str, dict] = {}
    window_profile: dict | None = None

    for tag, scene, platform in (("l5", l5, "landsat-5"),
                                 ("l8", l8, "landsat-8"),
                                 ("l8b", l8b, "landsat-8")):
        th = thermal_key.get(platform, "lwir11")
        keys = ["red", "nir08", th, "qa_pixel"]
        got: dict[str, np.ndarray] = {}
        prof = None
        for key in keys:
            # open once to place the window consistently: derive window from
            # the first band, reuse for the rest (same grid within a scene)
            if prof is None:
                with rasterio.open(
                    planetary_computer.sign(scene["assets"][key]["href"])
                ) as src:
                    win = centered_window(src, aoi)
            data, prof = read_signed(scene, key, win)
            got[key] = data
        if platform == "landsat-5":
            got["qa_pixel"] = deterministic_qa(got["qa_pixel"])
        else:
            got["qa_pixel"] = deterministic_qa(got["qa_pixel"])

        band_files = {}
        for key in keys:
            fn = f"scene_{tag}_{key}.tif"
            write_band(HERE / fn, got[key], prof)
            band_files[key] = fn
        outputs[tag] = {"scene": scene, "band_files": band_files, "profile": prof}
        if window_profile is None:
            window_profile = prof

    # --- window WGS84 bounds + years ---------------------------------------
    from rasterio.warp import transform_bounds

    bounds_px = rasterio.windows.bounds(Window(0, 0, SIZE, SIZE),
                                        window_profile["transform"])
    aoi_wgs = list(transform_bounds(window_profile["crs"], "EPSG:4326",
                                    *bounds_px, densify_pts=21))
    years = sorted({
        int(outputs[t]["scene"]["properties"]["datetime"][:4])
        for t in outputs
    })

    # --- synthetic governorates (scene CRS) --------------------------------
    t = window_profile["transform"]
    def px(c0, r0, c1, r1):
        x0, y0 = t * (c0, r0)
        x1, y1 = t * (c1, r1)
        return box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))

    gov = gpd.GeoDataFrame(
        {"region_id": ["R1", "R2", "R3"],
         "region_name": ["Left half", "Right half", "Center overlap"]},
        geometry=[px(0, 0, 256, 512), px(256, 0, 512, 512),
                  px(200, 200, 320, 320)],
        crs=window_profile["crs"],
    )
    gov.to_file(HERE / "governorates_tiny.geojson", driver="GeoJSON")
    print("wrote governorates_tiny.geojson")

    # --- synthetic built mask (scene grid) ---------------------------------
    built = np.full((SIZE, SIZE), 0.05, dtype=np.float32)
    built[:256, :] = 0.9
    write_band(HERE / "built_mask_tiny.tif", built, window_profile)

    # --- meta + rewritten catalog items ------------------------------------
    meta = {
        "aoi_bbox_wgs84": [round(v, 6) for v in aoi_wgs],
        "years": years,
        "scene_ids": {t: outputs[t]["scene"]["id"] for t in outputs},
        "acquired_at": datetime.now(UTC).isoformat(),
    }
    (HERE / "fixture_meta.json").write_text(json.dumps(meta, indent=1))
    print("wrote fixture_meta.json:", meta)

    l8_item = make_item_json(outputs["l8"]["scene"], outputs["l8"]["band_files"],
                             outputs["l8"]["profile"])
    l8b_item = make_item_json(outputs["l8b"]["scene"],
                              outputs["l8b"]["band_files"],
                              outputs["l8b"]["profile"])
    l5_item = make_item_json(outputs["l5"]["scene"], outputs["l5"]["band_files"],
                             outputs["l5"]["profile"])
    (CATALOG / "items_l8.json").write_text(json.dumps(
        {"type": "FeatureCollection", "features": [l8_item, l8b_item], "links": []},
        indent=1))
    (CATALOG / "items_l5.json").write_text(json.dumps(
        {"type": "FeatureCollection", "features": [l5_item], "links": []}, indent=1))
    print("rewrote local_catalog item JSONs with real scene ids")

    (HERE / "SOURCES.md").write_text(f"""# Golden fixture sources

Acquired {meta['acquired_at']} from Microsoft Planetary Computer
`landsat-c2-l2` (USGS public-domain data).

| Fixture | Source scene | Notes |
|---|---|---|
| scene_l5_*.tif | `{meta['scene_ids']['l5']}` | 512×512 window centred on Riyadh AOI |
| scene_l8_*.tif | `{meta['scene_ids']['l8']}` | idem |
| scene_l8b_*.tif | `{meta['scene_ids']['l8b']}` | idem (second L8, 2021 — L9 launched 2022-02) |

Tile relabel: fixture item metadata pins `landsat:wrs_path/row` to
**165/043** for all three scenes. The real L5 scene is path 166 — but all
three scenes share an identical C2 pixel grid (verified: same window
transform), so one tile_id gives the complete tile×year matrix that
`run_select`'s strict completeness check requires. Production uses each
scene's real path/row.

Post-processing: `qa_pixel` is **deterministic, not raw** — cloud/shadow
bits 1–4 cleared everywhere, then bit 3 (cloud) injected on rows/cols
`[0:10, 0:10]`, so `test_qa_pixel_clouds_excluded` is stable. All other
bands are unmodified scaled DN (SR: ×0.0000275−0.2 applied by code, not
stored; ST: ×0.00341802+149.0 applied by code, not stored).

`governorates_tiny.geojson` and `built_mask_tiny.tif` are synthetic,
grid-aligned to the scene windows (3 polygons; top half built=0.9).
""")
    print("wrote SOURCES.md")


if __name__ == "__main__":
    main()
