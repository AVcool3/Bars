"""Consensus and disagreement across sources."""
import numpy as np
import pytest

from bars.metrics.consensus import disagreement, logit_pool, pooled_interval


def test_pool_of_identical_sources_is_that_source():
    assert logit_pool([0.3, 0.3, 0.3]) == pytest.approx(0.3)


def test_pool_is_symmetric_and_weighted():
    assert logit_pool([0.2, 0.8]) == pytest.approx(0.5)
    assert logit_pool([0.2, 0.8], [3, 1]) < 0.5


def test_extremizing_moves_away_from_half():
    assert logit_pool([0.7, 0.7], extremize=1.5) > 0.7


def test_disagreement_is_the_range_with_fee_band_levels():
    # value = max - min in probability units; low <= 2 pts (fees), medium <= 5, else high
    d = disagreement([0.60, 0.67])
    assert d["value"] == pytest.approx(0.07) and d["level"] == "high" and d["measure"] == "range"
    assert disagreement([0.60, 0.61, 0.62])["level"] == "low"      # exactly 2 pts: still low
    assert disagreement([0.60, 0.62])["level"] == "low"            # float noise must not flip it
    assert disagreement([0.50, 0.55])["level"] == "medium"         # exactly 5 pts
    assert disagreement([0.50, 0.54])["level"] == "medium"
    assert disagreement([0.30, 0.70])["level"] == "high"
    # the old weighted std shrank a 7-point gap to ~3.5 points; the range does not
    assert disagreement([0.40, 0.47, 0.43])["value"] == pytest.approx(0.07)


def test_disagreement_is_order_independent_and_null_without_a_second_source():
    assert disagreement([0.67, 0.60]) == disagreement([0.60, 0.67])
    assert disagreement([0.5]) == {"value": None, "level": None, "measure": "range"}
    assert disagreement([]) == {"value": None, "level": None, "measure": "range"}
    assert disagreement([0.5, np.nan])["value"] is None          # NaN is not a second source


def test_pooled_interval_ignores_missing_intervals():
    lo, hi = pooled_interval([(0.4, 0.6), (None, None)], [1, 1])
    assert lo == pytest.approx(0.4) and hi == pytest.approx(0.6)
