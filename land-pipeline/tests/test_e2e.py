import json

import numpy as np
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
