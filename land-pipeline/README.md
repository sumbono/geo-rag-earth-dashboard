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
- **GHSL built-surface:** JRC (see `out/ghsl/` cache README note after first
  run; final URL recorded here by the Task 4 preflight).
