"""Public, read-only land-analysis endpoints (Plan 2, spec §6b).

File-backed by design: /meta and /regions serve the committed fixtures
verbatim (raw bytes — no re-serialization, so keys/values cannot drift);
missing fixtures degrade to an honest 404, never a 500. No auth: the data
is precomputed and public, and the map image source + <video> fetch these
cookie-free through the Next /api proxy.
"""

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_db
from app.deps import get_settings
from app.models import AnalysisRegionYear
from app.rate_limit import limiter

router = APIRouter(prefix="/analysis", tags=["analysis"])

_MISSING = "analysis fixtures not installed"

# Validation bounds for /ranking — the shipped data contract (2002-2026,
# 25 years; pinned by test_series_ar_rayth years == range(2002, 2027)).
_MIN_YEAR, _MAX_YEAR = 2002, 2026

# Five-metric allowlist (fresh-review Finding 3: built/green carry the
# spec-D4 built-vs-green contrast). User input is checked against this
# tuple and only ever maps to these fixed column attributes — the raw
# string never reaches SQL construction.
_METRICS = (
    "mean_c",
    "anomaly_c",
    "warming_rate_c_per_yr",
    "built_mean_c",
    "green_mean_c",
)


def _fixture(settings: Settings, name: str) -> Path:
    # Same access pattern as thumbs/auth (deferred minor #5): settings come
    # through Depends(get_settings), which returns the live app.state.settings.
    return Path(settings.analysis_dir) / name


def _require(path: Path) -> Path:
    if not path.is_file():
        raise HTTPException(status_code=404, detail=_MISSING)
    return path


@router.get("/meta")
@limiter.limit("300/minute")  # plan Global Constraint: generous per-endpoint backstop
def get_meta(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    """The shipped manifest.json, verbatim (honesty contract: every key)."""
    path = _require(_fixture(settings, "manifest.json"))
    return Response(content=path.read_bytes(), media_type="application/json")


@router.get("/regions")
@limiter.limit("300/minute")
def get_regions(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    """The shipped regions.geojson FeatureCollection, verbatim."""
    path = _require(_fixture(settings, "regions.geojson"))
    return Response(content=path.read_bytes(), media_type="application/geo+json")


@router.get("/frames")
@limiter.limit("300/minute")
def get_frames(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Frame + animation URLs for the map overlay and the <video> player.

    Years come from the shipped manifest (never hardcoded). URLs carry the
    /api prefix because only /api/* is proxied by the Next middleware
    (Finding 1) — clients use them verbatim, no path building anywhere.
    frame_bounds is deliberately NOT repeated here: /meta stays the single
    source of truth. Any referenced file missing → honest 404.
    """
    manifest = json.loads(_require(_fixture(settings, "manifest.json")).read_text())
    base = Path(settings.analysis_dir)
    frames = []
    for year in manifest["years"]:
        rel = f"frames/frame_{year}.webp"
        if not (base / rel).is_file():
            raise HTTPException(status_code=404, detail=_MISSING)
        frames.append({"year": year, "url": f"/api/analysis-assets/{rel}"})
    animation_rel = "animation/land_analysis_ksa.mp4"
    if not (base / animation_rel).is_file():
        raise HTTPException(status_code=404, detail=_MISSING)
    return {
        "frames": frames,
        "animation_url": f"/api/analysis-assets/{animation_rel}",
    }


@router.get("/series")
@limiter.limit("300/minute")
def get_series(
    request: Request,
    region_id: str = Query(...),
    session: Session = Depends(get_db),
) -> dict:
    """One region's 25-year points, ordered by year (nulls kept as nulls)."""
    stmt = (
        select(
            AnalysisRegionYear.region_name,
            AnalysisRegionYear.year,
            AnalysisRegionYear.mean_c,
            AnalysisRegionYear.anomaly_c,
            AnalysisRegionYear.warming_rate_c_per_yr,
        )
        .where(AnalysisRegionYear.region_id == region_id)
        .order_by(AnalysisRegionYear.year)
    )
    rows = session.execute(stmt).all()
    if not rows:
        raise HTTPException(status_code=404, detail="unknown region_id")
    return {
        "region_id": region_id,
        "region_name": rows[0].region_name,
        "points": [
            {
                "year": row.year,
                "mean_c": row.mean_c,
                "anomaly_c": row.anomaly_c,
                "warming_rate_c_per_yr": row.warming_rate_c_per_yr,
            }
            for row in rows
        ],
    }


@router.get("/ranking")
@limiter.limit("300/minute")
def get_ranking(
    request: Request,
    year: int = Query(...),
    metric: str = Query(...),
    session: Session = Depends(get_db),
) -> dict:
    """All regions for one year, ranked by the allowlisted metric DESC, NULLs last."""
    if metric not in _METRICS:
        raise HTTPException(
            status_code=400,
            detail=f"unknown metric; allowed: {', '.join(_METRICS)}",
        )
    if not (_MIN_YEAR <= year <= _MAX_YEAR):
        raise HTTPException(
            status_code=400, detail=f"year outside {_MIN_YEAR}-{_MAX_YEAR}"
        )
    col = getattr(AnalysisRegionYear, metric)  # fixed attribute, post-allowlist
    stmt = (
        select(
            AnalysisRegionYear.region_id,
            AnalysisRegionYear.region_name,
            col.label("value"),
        )
        .where(AnalysisRegionYear.year == year)
        .order_by(col.desc().nulls_last())
    )
    rows = session.execute(stmt).all()
    return {
        "year": year,
        "metric": metric,
        "rows": [
            {
                "region_id": row.region_id,
                "region_name": row.region_name,
                "value": row.value,
            }
            for row in rows
        ],
    }
