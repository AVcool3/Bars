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


def test_disagreement_levels():
    assert disagreement([0.60, 0.61, 0.62])["level"] == "low"
    assert disagreement([0.50, 0.65])["level"] == "medium"
    assert disagreement([0.30, 0.70])["level"] == "high"
    assert disagreement([0.5])["level"] == "n/a"


def test_pooled_interval_ignores_missing_intervals():
    lo, hi = pooled_interval([(0.4, 0.6), (None, None)], [1, 1])
    assert lo == pytest.approx(0.4) and hi == pytest.approx(0.6)
