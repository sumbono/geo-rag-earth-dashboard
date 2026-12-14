"""Stage 5: frames + animation with ONE fixed color scale.

vmin/vmax are pooled 2nd/98th percentiles across ALL yearly display
buffers, computed once — a per-frame normalization would make the
animation lie about change (Review Focus #1). One Normalize + RdYlBu_r
maps every frame; NaN (no data) renders transparent in the WebP frames
and white in the animation.
"""

from __future__ import annotations

import json
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
from matplotlib import colormaps
from matplotlib.colors import Normalize
from PIL import Image, ImageDraw, ImageFont

from land_pipeline.config import PipelineConfig
from land_pipeline.grid import display_grid

UNIT = "°C"
ANIM_PX = 1024          # animation long side
ANIM_FPS = 10


def _load_buffers(cfg: PipelineConfig) -> dict[int, np.ndarray]:
    return {
        year: np.load(cfg.out_dir / "display" / f"{year}.npy")
        for year in cfg.years
    }


def _color_scale(buffers: dict[int, np.ndarray],
                 percentiles: tuple[float, float]) -> dict:
    pooled = np.concatenate([b.ravel() for b in buffers.values()])
    pooled = pooled[np.isfinite(pooled)]
    if pooled.size == 0:
        raise ValueError("no finite LST values in any display buffer")
    p_lo, p_hi = np.percentile(pooled, list(percentiles))
    return {"unit": UNIT, "vmin": float(p_lo), "vmax": float(p_hi)}


def _rgba(buffer: np.ndarray, norm: Normalize, cmap) -> np.ndarray:
    """float buffer → RGBA uint8 (NaN → fully transparent)."""
    finite = np.isfinite(buffer)
    scaled = np.zeros(buffer.shape, dtype="float64")
    scaled[finite] = norm(buffer[finite])
    rgba = cmap(scaled)                       # (…, 4) float in [0, 1]
    rgba[..., 3] = np.where(finite, rgba[..., 3], 0.0)
    return (rgba * 255).round().astype(np.uint8)


def _animation_frame(rgba: np.ndarray, year: int) -> np.ndarray:
    """RGBA → opaque RGB at animation size, year label burned top-left."""
    im = Image.fromarray(rgba, mode="RGBA")
    # scale long side to ANIM_PX
    long_side = max(im.size)
    if long_side != ANIM_PX:
        ratio = ANIM_PX / long_side
        im = im.resize((round(im.width * ratio), round(im.height * ratio)),
                       Image.Resampling.BILINEAR)
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    bg.alpha_composite(im)
    draw = ImageDraw.Draw(bg)
    font = ImageFont.load_default(size=max(12, ANIM_PX // 24))
    draw.text((8, 8), str(year), fill=(20, 20, 20, 255), font=font)
    return np.array(bg.convert("RGB"))


def run_frames(cfg: PipelineConfig) -> list[Path]:
    grid = display_grid(cfg)  # single shared extent definition (stage 3/5/6)
    buffers = _load_buffers(cfg)
    expected = (grid.height, grid.width)
    for year, buf in buffers.items():
        if buf.shape != expected:
            raise ValueError(
                f"buffer {year} shape {buf.shape} != display grid {expected} "
                "(stage 3 and stage 5 disagree on the grid)")
    scale = _color_scale(buffers, cfg.color_percentiles)

    out_dir = cfg.out_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    anim_dir = cfg.out_dir / "animation"
    anim_dir.mkdir(parents=True, exist_ok=True)
    (cfg.out_dir / "color_scale.json").write_text(json.dumps(scale, indent=1))

    norm = Normalize(vmin=scale["vmin"], vmax=scale["vmax"])
    cmap = colormaps["RdYlBu_r"]

    frame_paths: list[Path] = []
    anim_frames: list[np.ndarray] = []
    for year in sorted(buffers):
        rgba = _rgba(buffers[year], norm, cmap)
        path = out_dir / f"frame_{year}.webp"
        # quality=55: smooth LST maps compress well; the15MB committed
        # fixture budget (D7) is the constraint, mp4 is the primary anim
        Image.fromarray(rgba, mode="RGBA").save(path, "WEBP", quality=55)
        frame_paths.append(path)
        anim_frames.append(_animation_frame(rgba, year))

    mp4 = anim_dir / "land_analysis_ksa.mp4"
    writer = imageio.get_writer(mp4, fps=ANIM_FPS, codec="libx264",
                                pixelformat="yuv420p",
                                macro_block_size=None)
    try:
        for frame in anim_frames:
            writer.append_data(frame)
    finally:
        writer.close()

    # GIF dropped at the size-budget ladder (D7: fixtures ≤15MB — the mp4
    # is the primary animation; a19MB GIF blew the budget on its own)
    return frame_paths
