import json

import numpy as np
import pandas as pd
from conftest import TESTS_FIXTURES, _register_local
from land_pipeline.accumulate import run_accumulate
from land_pipeline.config import PipelineConfig
from land_pipeline.discover import run_discover
from land_pipeline.frames import run_frames
from land_pipeline.package import run_package
from land_pipeline.select import run_select
from land_pipeline.zonal import run_zonal

STAGES = {
    "discover": run_discover,
    "select": run_select,
    "accumulate": run_accumulate,
    "zonal": run_zonal,
    "frames": run_frames,
    "package": run_package,
}


def run_stage(stage: str, cfg: PipelineConfig):
    return STAGES[stage](cfg)


import pytest


@pytest.fixture
def e2e_cfg(tmp_path, mock_local_stac) -> PipelineConfig:
    """Full-path config over the committed local catalog, years 2020–2021.

    discover+select pre-run so the brief's resume test can start at
    accumulate; committed boundaries + built mask keep the whole path
    offline (CI gate).
    """
    meta = json.loads((TESTS_FIXTURES / "fixture_meta.json").read_text())
    cfg = PipelineConfig(
        aoi_bbox=tuple(meta["aoi_bbox_wgs84"]),
        years=(2020, 2021),
        out_dir=tmp_path / "out",
        fixtures_dir=tmp_path / "fx",
        catalog_url="https://fixture.local/stac/v1",
        boundaries_path=TESTS_FIXTURES / "governorates_tiny.geojson",
        built_mask_path=TESTS_FIXTURES / "built_mask_tiny.tif",
        workers=1,  # deterministic single-process in tests
    )
    _register_local(mock_local_stac, cfg.catalog_url)
    run_discover(cfg)
    run_select(cfg)
    return cfg


def test_e2e_all_stages_produce_full_artifact_set(e2e_cfg):
    for stage in ("discover", "select", "accumulate", "zonal", "frames",
                  "package"):
        run_stage(stage, e2e_cfg)
    fx = e2e_cfg.fixtures_dir
    assert (fx / "manifest.json").exists() and (fx / "seed.sql").exists()
    assert len(list((fx / "frames").glob("frame_*.webp"))) == 2
    assert (fx / "animation/land_analysis_ksa.mp4").stat().st_size > 0


def test_resume_is_idempotent(e2e_cfg):
    run_stage("accumulate", e2e_cfg)
    first = (e2e_cfg.out_dir / "analysis_table.csv").read_text()
    first_buffer = np.load(e2e_cfg.out_dir / "display" / "2020.npy")
    # delete one tile's PARTIAL — the skip key under the parallel design —
    # forcing a true reprocess of that tile while other partials are kept:
    some_partial = (e2e_cfg.out_dir / "checkpoints" / "partials"
                    / "2020_p165r043.npz")
    assert some_partial.exists()
    some_partial.unlink()
    run_stage("accumulate", e2e_cfg)
    assert (e2e_cfg.out_dir / "analysis_table.csv").read_text() == first
    np.testing.assert_array_equal(
        np.load(e2e_cfg.out_dir / "display" / "2020.npy"), first_buffer)
    assert some_partial.exists()  # reprocessed and rewritten


def test_parallel_workers_match_sequential(tmp_path, mock_local_stac):
    """workers=2 must produce byte-identical output to workers=1.

    Merge reads partials in sorted order, so float sums land in the same
    sequence regardless of which worker finished first.
    """
    def run(tag: str, workers: int):
        cfg = PipelineConfig(
            aoi_bbox=(46.673148, 24.679924, 46.826928, 24.820354),
            years=(2020, 2021),
            out_dir=tmp_path / tag / "out",
            fixtures_dir=tmp_path / tag / "fx",
            catalog_url="https://fixture.local/stac/v1",
            boundaries_path=TESTS_FIXTURES / "governorates_tiny.geojson",
            built_mask_path=TESTS_FIXTURES / "built_mask_tiny.tif",
            workers=workers,
        )
        run_discover(cfg)
        run_select(cfg)
        run_accumulate(cfg)
        return cfg

    _register_local(mock_local_stac, "https://fixture.local/stac/v1")
    seq = run("seq", 1)
    par = run("par", 2)
    assert ((seq.out_dir / "analysis_table.csv").read_text()
            == (par.out_dir / "analysis_table.csv").read_text())
    np.testing.assert_array_equal(
        np.load(seq.out_dir / "display" / "2020.npy"),
        np.load(par.out_dir / "display" / "2020.npy"))


def test_chunk_invariance(tmp_path, mock_local_stac, monkeypatch):
    """Strips must not change results.

    The fixture window is 512 rows: the default CHUNK_ROWS (2040) is a
    single strip, monkeypatching to 99 (divisible by SR_DECIM) forces six
    strips with halo seams. Sums may differ in last-ULP float order
    (rasterstats full-array vs strip sums) and the display warp runs in
    different call shapes — so equality is tight-tolerance, not bitwise.
    """
    from land_pipeline import accumulate as acc_mod

    def run(tag: str):
        cfg = PipelineConfig(
            aoi_bbox=(46.673148, 24.679924, 46.826928, 24.820354),
            years=(2020, 2021),
            out_dir=tmp_path / tag / "out",
            fixtures_dir=tmp_path / tag / "fx",
            catalog_url="https://fixture.local/stac/v1",
            boundaries_path=TESTS_FIXTURES / "governorates_tiny.geojson",
            built_mask_path=TESTS_FIXTURES / "built_mask_tiny.tif",
            workers=1,
        )
        run_discover(cfg)
        run_select(cfg)
        run_accumulate(cfg)
        return cfg

    _register_local(mock_local_stac, "https://fixture.local/stac/v1")
    single = run("single")                 # default: one strip
    monkeypatch.setattr(acc_mod, "CHUNK_ROWS", 99)  # 99 % 3 == 0 → 6 strips
    multi = run("multi")

    a = pd.read_csv(single.out_dir / "analysis_table.csv")
    b = pd.read_csv(multi.out_dir / "analysis_table.csv")
    # STATS must be strip-invariant to float order only
    pd.testing.assert_frame_equal(a, b, rtol=1e-9, atol=1e-6)

    # DISPLAY: product-relevant invariants, not bit-equality. UTM→Mercator
    # warp approximation is call-shape dependent (empirically: same-CRS
    # reprojections are bit-exact at 0.0, so the residue is projection
    # iteration, bounded by inter-pixel gradient ≈0.83°C observed, global
    # not seam-localized). The product renders ONE fixed layout for all 25
    # frames (self-consistent) with exact stats; edge nan swaps (±0.02% of
    # pixels) are transparent map edges either way.
    da = np.load(single.out_dir / "display" / "2020.npy")
    db = np.load(multi.out_dir / "display" / "2020.npy")
    fin_a, fin_b = np.isfinite(da), np.isfinite(db)
    assert (fin_a ^ fin_b).sum() <= 0.001 * da.size   # nan sets agree ≤0.1%
    both = fin_a & fin_b
    np.testing.assert_allclose(da[both], db[both], rtol=0, atol=1.0)


def test_partial_scene_fingerprint_mismatch_raises(e2e_cfg):
    """Resume must refuse partials built from a different scene set
    (review Important #6 — silent old/new mixing on selection change)."""
    run_stage("accumulate", e2e_cfg)
    p = (e2e_cfg.out_dir / "checkpoints" / "partials" / "2020_p165r043.npz")
    data = dict(np.load(p, allow_pickle=False))
    data["scenes"] = np.array(["SOME_OTHER_SCENE"])
    np.savez(p, **data)
    with pytest.raises(RuntimeError, match="different scene set"):
        run_stage("accumulate", e2e_cfg)
