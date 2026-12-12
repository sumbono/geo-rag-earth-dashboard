# land-pipeline

Offline pipeline that computes annual land-surface temperature (LST) for the
whole Kingdom of Saudi Arabia, 2002–2026, from public Landsat Collection 2
data, and packages the fixtures the dashboard's Land Analysis door serves.

## Rerun (from this directory)

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m land_pipeline --stage all --config config/ksa-default.json
```

Stages run in order (discover → select → accumulate → zonal → frames →
package) and checkpoint per tile/year under `out/` — re-running the same
command resumes instead of restarting. The real full run executes at low
priority (`nice -n 10`) and is expected to stay under 10 GB temp disk.

Packaged output lands in `../fixtures/land-analysis/` (manifest, seed SQL,
regions GeoJSON, frames, animation) — committed; everything under `out/` is
gitignored.

## Google Earth Engine is deliberately not used

This pipeline contains no Google Earth Engine code, dependency, or
configuration — by design (spec D12). Earth Engine requires a Google
account and approval, and its catalog is not reproducible outside Google's
infrastructure. This pipeline reads the same public Landsat Collection 2
products directly from Microsoft Planetary Computer's STAC API, so every
stage runs on any Linux box with the requirements in this file. If a stage
ever stalls, the contingency ladder stays inside open source: alternate LST
method → alternate catalog (Earth Search / eodag) → stop and ask.

## Data attribution

- **Landsat Collection 2:** USGS (public domain).
- **Admin boundaries:** geoBoundaries — **CC BY-SA 2.0** (verified from the
  API's `boundaryLicense` field). The derived `regions.geojson` ships under
  CC BY-SA 2.0 as well (ShareAlike).
- **GHSL built-surface:** JRC, **CC BY 4.0** — public AWS mirror bucket
  `jrc-ghsl` (eu-central-1), COG verified HTTP 200 on 2026-12-12:
  `https://jrc-ghsl.s3.eu-central-1.amazonaws.com/ghs-built-s/r2023a/54009/100m/2025/GHS_BUILT_S_E2025_GLOBE_R2023A_54009_100_V1_0.tif`
  (GHS-BUILT-S **R2023A**, epoch E2025, 100 m, EPSG:54009 — the public
  bucket carries R2023A for `ghs-built-s`; R2025A exists only in the WUP
  series. Values are m² built per 100 m cell, fraction = DN / 10000).
