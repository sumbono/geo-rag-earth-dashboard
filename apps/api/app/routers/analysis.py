"""Public, read-only land-analysis endpoints (Plan 2, spec §6b).

File-backed by design: /meta and /regions serve the committed fixtures
verbatim (raw bytes — no re-serialization, so keys/values cannot drift);
missing fixtures degrade to an honest 404, never a 500. No auth: the data
is precomputed and public, and the map image source + <video> fetch these
cookie-free through the Next /api proxy.
"""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AnalysisRegionYear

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


def _fixture(request: Request, name: str) -> Path:
    return Path(request.app.state.settings.analysis_dir) / name


def _require(path: Path) -> Path:
    if not path.is_file():
        raise HTTPException(status_code=404, detail=_MISSING)
    return path


@router.get("/meta")
def get_meta(request: Request) -> Response:
    """The shipped manifest.json, verbatim (honesty contract: every key)."""
    path = _require(_fixture(request, "manifest.json"))
    return Response(content=path.read_bytes(), media_type="application/json")


@router.get("/regions")
def get_regions(request: Request) -> Response:
    """The shipped regions.geojson FeatureCollection, verbatim."""
    path = _require(_fixture(request, "regions.geojson"))
    return Response(content=path.read_bytes(), media_type="application/geo+json")


@router.get("/series")
def get_series(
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
def get_ranking(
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
