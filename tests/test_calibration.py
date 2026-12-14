"""Scoring rules: the identities and the 'no false alarm on honest prices' property."""
import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bars.metrics import calibration as C


def test_excess_brier_is_zero_on_average_for_calibrated_prices():
    # The whole Phase 0 design rests on this: an honest price has EB ~ 0 at ANY p.
    rng = np.random.default_rng(0)
    for p in (0.05, 0.3, 0.5, 0.8):
        y = rng.random(200_000) < p
        assert C.excess_brier(np.full(len(y), p), y).mean() == pytest.approx(0, abs=2e-3)


def test_excess_brier_expectation_formula_and_its_sign():
    # E[EB] = (p - q)(2p - 1): positive if the price is too extreme, negative if too timid.
    rng = np.random.default_rng(1)
    for p, q in [(0.7, 0.5), (0.3, 0.5), (0.7, 0.9), (0.5, 0.3)]:
        y = rng.random(400_000) < q
        assert C.excess_brier(np.full(len(y), p), y).mean() == pytest.approx(
            C.expected_excess_brier(p, q), abs=3e-3)
    assert C.expected_excess_brier(0.7, 0.5) > 0       # too extreme -> penalised
    assert C.expected_excess_brier(0.7, 0.9) < 0       # too timid -> looks "better" (a known blind spot)
    assert C.expected_excess_brier(0.5, 0.3) == 0      # at 50% the price is never penalised


def test_noisy_prices_have_positive_excess_brier_on_average():
    # Price = truth + zero-mean noise (in probability): E[EB] ~ 2 Var(noise) > 0.
    rng = np.random.default_rng(5)
    q = rng.uniform(0.2, 0.8, 400_000)
    p = np.clip(q + rng.normal(0, 0.1, len(q)), 0.01, 0.99)
    y = rng.random(len(q)) < q
    assert C.excess_brier(p, y).mean() == pytest.approx(2 * 0.1 ** 2, abs=3e-3)


def test_price_matched_gap_compares_like_with_like():
    # Same prices in both groups; group D's outcomes are coin flips, group A's follow the price.
    rng = np.random.default_rng(6)
    p = rng.uniform(0.1, 0.9, 20_000)
    g = np.where(np.arange(len(p)) % 2 == 0, "A", "D")
    q = np.where(g == "A", p, 0.5)
    y = (rng.random(len(p)) < q).astype(float)
    df = pd.DataFrame({"price": p, "grade": g, "brier": C.brier(p, y)})
    gap = C.price_matched_gap(df, "grade")
    # D: E[(p-y)^2] = (p-0.5)^2 + 0.25;  A: p(1-p) = 0.25 - (p-0.5)^2  -> gap = 2 (p-0.5)^2.
    # For p ~ U(0.1, 0.9): E[2 (p-0.5)^2] = 2 * 0.8^2 / 12 ~= 0.107
    assert gap == pytest.approx(2 * 0.8 ** 2 / 12, abs=0.01)


def test_murphy_identity_is_exact_when_forecasts_are_constant_in_bins():
    rng = np.random.default_rng(2)
    p = rng.choice([0.05, 0.25, 0.45, 0.65, 0.85], 5000)
    y = (rng.random(5000) < np.clip(p + 0.1, 0, 1)).astype(float)
    d = C.murphy_decomposition(p, y)
    assert d["brier"] == pytest.approx(d["reliability"] - d["resolution"] + d["uncertainty"], abs=1e-12)


def test_calibration_slope_recovers_overconfidence():
    rng = np.random.default_rng(3)
    p = rng.uniform(0.02, 0.98, 50_000)
    true = 1 / (1 + np.exp(-0.6 * np.log(p / (1 - p))))     # truth is less extreme than the price
    y = rng.random(len(p)) < true
    a, b = C.calibration_slope(p, y)
    assert b == pytest.approx(0.6, abs=0.05)
    assert a == pytest.approx(0.0, abs=0.05)


@settings(max_examples=200, deadline=None)
@given(st.integers(0, 500), st.integers(1, 500))
def test_wilson_interval_is_inside_0_1_and_contains_the_estimate(k, n):
    k = min(k, n)
    lo, hi = C.wilson_interval(k, n)
    assert 0 <= lo <= k / n + 1e-12 and k / n <= hi + 1e-12 and hi <= 1


def test_cluster_bootstrap_ci_covers_the_truth_and_resamples_clusters():
    rng = np.random.default_rng(4)
    # 200 clusters of 5 correlated markets; true mean 0.
    shared = np.repeat(rng.normal(0, 1, 200), 5)
    df = pd.DataFrame({"cluster": np.repeat(np.arange(200), 5), "v": shared + rng.normal(0, 0.1, 1000)})
    r = C.cluster_bootstrap(df, "cluster", lambda d: d["v"].mean(), n_boot=500)
    assert r["ci"][0] < 0 < r["ci"][1]
    # A naive (market-level) CI would be ~sqrt(5) times narrower; the cluster CI must not be.
    naive_half_width = 1.96 * df["v"].std() / np.sqrt(len(df))
    assert (r["ci"][1] - r["ci"][0]) / 2 > 1.7 * naive_half_width
