# Golden fixture sources

Acquired 2026-12-12T06:38:37.701188+00:00 from Microsoft Planetary Computer
`landsat-c2-l2` (USGS public-domain data).

| Fixture | Source scene | Notes |
|---|---|---|
| scene_l5_*.tif | `LT05_L2SP_166043_20020730_02_T1` | 512×512 window centred on Riyadh AOI |
| scene_l8_*.tif | `LC08_L2SP_165043_20200926_02_T1` | idem |
| scene_l8b_*.tif | `LC08_L2SP_165043_20210913_02_T1` | idem (second L8, 2021 — L9 launched 2022-02) |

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
