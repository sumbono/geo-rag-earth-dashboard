"""The ONE display-grid definition (EPSG:3857) shared by stages 3, 5 and 6.

accumulate writes yearly buffers on this grid, frames renders them, package
derives manifest `frame_bounds` from `bounds_wgs84` — they must never
disagree, which is why all three import from here.
"""

from __future__ import annotations

from dataclasses import dataclass

from affine import Affine
from rasterio.transform import from_bounds
from rasterio.warp import transform_bounds

from land_pipeline.config import PipelineConfig

MERCATOR = "EPSG:3857"
WGS84 = "EPSG:4326"


@dataclass(frozen=True)
class DisplayGrid:
    transform: Affine          # pixel → EPSG:3857 metres
    width: int
    height: int
    bounds_wgs84: tuple[float, float, float, float]  # (w, s, e, n) = frame_bounds


def display_grid(cfg: PipelineConfig) -> DisplayGrid:
    """AOI bbox → aspect-preserving Web-Mercator grid, long side = display_px."""
    w, s, e, n = cfg.aoi_bbox
    w_m, s_m, e_m, n_m = transform_bounds(WGS84, MERCATOR, w, s, e, n,
                                          densify_pts=21)
    dw, dh = e_m - w_m, n_m - s_m
    px = cfg.display_px
    if dw >= dh:
        width = px
        height = max(1, round(px * dh / dw))
    else:
        height = px
        width = max(1, round(px * dw / dh))
    transform = from_bounds(w_m, s_m, e_m, n_m, width, height)
    return DisplayGrid(transform=transform, width=width, height=height,
                       bounds_wgs84=(w, s, e, n))
