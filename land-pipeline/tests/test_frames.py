import json

from conftest import PLANTED_XY, YEARS_25
from PIL import Image


def pixel_rgb(path, xy):
    """(row, col) → (r, g, b) of the rendered WebP."""
    with Image.open(path) as im:
        return im.convert("RGB").getpixel((xy[1], xy[0]))


def test_frames_share_manifest_color_scale(frames_out, color_scale):
    # frames_out is the out/frames directory (brief's fixture shape ruling);
    # color_scale.json lives at out/color_scale.json = frames_out.parent
    assert [f.name for f in sorted(frames_out.iterdir())] == [
        f"frame_{y}.webp" for y in YEARS_25
    ]
    cs = json.loads((frames_out.parent / "color_scale.json").read_text())
    assert cs["vmin"] == color_scale["vmin"] and cs["vmax"] == color_scale["vmax"]


def test_same_value_renders_same_color_in_every_frame(frames_out):
    # the real fixed-scale guarantee: the planted 25.0 °C pixel must come out
    # with byte-identical RGB in frame 2002 and frame 2026 — a per-frame
    # normalization bug fails this immediately
    rgb_2002 = pixel_rgb(frames_out / "frame_2002.webp", PLANTED_XY)
    rgb_2026 = pixel_rgb(frames_out / "frame_2026.webp", PLANTED_XY)
    assert rgb_2002 == rgb_2026


def test_animation_files_exist_and_frame_count_matches(frames_out):
    assert len(list(frames_out.glob("frame_*.webp"))) == 25
    assert (frames_out.parent / "animation/land_analysis_ksa.mp4").stat().st_size > 0
