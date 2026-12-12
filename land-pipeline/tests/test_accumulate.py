import numpy as np
import pandas as pd
import pytest
from land_pipeline.accumulate import _signed, qa_mask, run_accumulate, scale_st_dn


def test_st_dn_scales_to_kelvin():
    # fixture COG stores lwir11 DN = 15000 → K = 15000*0.00341802 + 149.0
    assert scale_st_dn(np.array([15000]))[0] == pytest.approx(200.2703, abs=1e-3)


def test_qa_pixel_clouds_excluded(golden_scene):
    # fixture qa_pixel: bit 3 (cloud) set on a known 10×10 block; the real
    # L5 window additionally carries fill (bit 0, DN=0 → −124 °C) in the
    # bottom-right corner — the mask must exclude BOTH (brief's literal
    # `mask[10:,10:].all()` cannot hold on an honest real scene; ruling in
    # ledger).
    mask = qa_mask(golden_scene.qa)          # True = valid (L8)
    assert not mask[0:10, 0:10].any()        # injected cloudy block excluded
    assert mask[10:430, 10:490].all()        # clear interior all valid
    # fill (bit0) exclusion — proven on the L5 fixture, which really has fill:
    mask5 = qa_mask(golden_scene.qa_l5)
    fill5 = (golden_scene.qa_l5.astype(np.uint16) & 1) == 1
    assert fill5.any()                       # fixture still carries real fill
    assert not mask5[fill5].any()            # every fill pixel excluded


def test_lst_desert_range_is_plausible(golden_scene, ksa_cfg_tiny):
    run_accumulate(ksa_cfg_tiny)
    table = pd.read_csv(ksa_cfg_tiny.out_dir / "analysis_table.csv")
    means = table.sum_c / table.count_c
    assert means.between(0, 85).all()  # sanity band wide enough for real
    # desert data: Arabian midday surface temps can exceed 70 °C, and the
    # fixture may be summer-biased — a tight bound fails on TRUE data
    assert table.count_c.gt(0).all()         # never NaN/zero-count rows


def test_signed_delegates_all_http_urls(monkeypatch):
    # Regression: the old condition required "planetarycomputer" in the URL,
    # but PC assets live on *.blob.core.windows.net — real runs opened
    # UNSIGNED private blobs and died with Azure 409 (Task 9 preflight).
    calls = []
    fake_sign = lambda u: (calls.append(u), u + "?sig=fake")[1]
    monkeypatch.setattr("land_pipeline.accumulate.planetary_computer.sign",
                        fake_sign)
    azure = ("https://landsateuwest.blob.core.windows.net/landsat-c2/"
             "x_QA_PIXEL.TIF")
    out = _signed(azure)
    assert calls == [azure]                     # sign() WAS invoked
    assert out == azure + "?sig=fake"           # signed result used
    assert _signed("tests/fixtures/x.tif") == "tests/fixtures/x.tif"  # local
