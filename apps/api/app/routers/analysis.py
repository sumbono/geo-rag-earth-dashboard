"""Public, read-only land-analysis endpoints (Plan 2, spec §6b).

File-backed by design: /meta and /regions serve the committed fixtures
verbatim (raw bytes — no re-serialization, so keys/values cannot drift);
missing fixtures degrade to an honest 404, never a 500. No auth: the data
is precomputed and public, and the map image source + <video> fetch these
cookie-free through the Next /api proxy.
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response

router = APIRouter(prefix="/analysis", tags=["analysis"])

_MISSING = "analysis fixtures not installed"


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
