import pandas as pd
import pytest
from land_pipeline.errors import CheckpointError
from land_pipeline.zonal import finalize_zonal

# region R spans two tiles (same year): tile A sum=100 count=10, tile B
# sum=30 count=30 — naive mean-of-means = (10+1)/2 = 5.5 — WRONG
TWO_TILE_ROWS = [
    {"region_id": "R", "region_name": "Region R", "year": 2010,
     "sum_c": 100.0, "count_c": 10,
     "sum_built_c": 50.0, "count_built_c": 5,
     "sum_green_c": 0.0, "count_green_c": 0,
     "sum_ndvi": 1.0, "count_ndvi": 10},
    {"region_id": "R", "region_name": "Region R", "year": 2010,
     "sum_c": 30.0, "count_c": 30,
     "sum_built_c": 0.0, "count_built_c": 0,
     "sum_green_c": 0.0, "count_green_c": 0,
     "sum_ndvi": 3.0, "count_ndvi": 30},
]


def test_merged_mean_is_sum_count_weighted():
    final = finalize_zonal(pd.DataFrame(TWO_TILE_ROWS))
    row = final.loc[final.region_id == "R"]
    assert row["mean_c"].item() == pytest.approx(3.25)  # 130/40, not 5.5
    assert row["built_mean_c"].item() == pytest.approx(10.0)  # 50/5
    assert pd.isna(row["green_mean_c"].item())  # count 0 → null, not 0
    assert row["year"].item() == 2010            # year grain preserved (T7)


def test_zero_count_region_raises():
    df = pd.DataFrame([{**TWO_TILE_ROWS[0], "sum_c": 0.0, "count_c": 0}])
    with pytest.raises(CheckpointError) as ei:
        finalize_zonal(df)
    assert "R" in str(ei.value)


def test_single_year_zero_is_null_not_fatal():
    """A region-year with no valid pixels is an honest NULL (observed:
    Ar Rayth 2012 under cap-2 dry-season shortlisting); only ALL-years
    zero raises."""
    rows = [
        {"region_id": "R", "region_name": "R", "year": 2011,
         "sum_c": 100.0, "count_c": 10,
         "sum_built_c": 0.0, "count_built_c": 0,
         "sum_green_c": 0.0, "count_green_c": 0,
         "sum_ndvi": 1.0, "count_ndvi": 10},
        {"region_id": "R", "region_name": "R", "year": 2012,
         "sum_c": 0.0, "count_c": 0,
         "sum_built_c": 0.0, "count_built_c": 0,
         "sum_green_c": 0.0, "count_green_c": 0,
         "sum_ndvi": 0.0, "count_ndvi": 0},
    ]
    final = finalize_zonal(pd.DataFrame(rows))
    row2012 = final[final["year"] == 2012].iloc[0]
    assert pd.isna(row2012["mean_c"])          # NULL, not raised, not 0
    assert final[final["year"] == 2011]["mean_c"].item() == pytest.approx(10.0)
