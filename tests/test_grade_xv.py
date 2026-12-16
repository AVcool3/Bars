"""Grade XV1 (cross-venue agreement, Study 2) on synthetic pairs.

These run before any real cross-venue history exists, to check that:
* disagreement is symmetric and is the range for 3+ venues,
* the cut-offs can only see disagreement values, never outcomes,
* letters are monotone in disagreement, ties go to the better letter, and
  repeated cut-offs do not break anything,
* both venues of a pair always get the same letter (so every grade has the
  same venue mix: the Phase 0 venue confound cannot happen),
* the pre-registered filters keep or drop both venues of a pair together,
* a planted effect (noisier questions disagree more AND their consensus is
  further from the truth) is detected by the pre-registered primary
  statistic, and a null (disagreement unrelated to consensus error) is not,
* per-venue prices show a gap even under that null (two prices far apart
  cannot both be near the truth), which is why the primary test uses the
  consensus and the per-venue test is read next to ``mechanical_floor``.
"""
import inspect

import numpy as np
import pandas as pd
import pytest

from bars import grade_xv as XV
from bars.metrics.calibration import cluster_bootstrap
from bars.phase0 import matched_gap


def _sig(z):
    return 1 / (1 + np.exp(-z))


def synthetic_pairs(n=2400, effect=1.0, seed=0, days=240):
    """Matched pairs whose two prices are noisy reads of a true probability q.

    Everything happens in log-odds, where the equal-weight log-odds pool (the
    consensus) is exactly the average of the two venues:
        venue logit = logit(q) + common +/- split/2
    * ``split`` makes the venues disagree; its size varies by pair (sd).
    * ``common`` moves BOTH venues, so it is the consensus's own error.
    With ``effect`` = 1, pairs that disagree more also have a bigger common
    error (disagreement signals real uncertainty: the claim XV1 tests).
    With ``effect`` = 0, the common error has the same size for every pair,
    so disagreement says nothing about how wrong the consensus is.
    """
    rng = np.random.default_rng(seed)
    q = rng.uniform(0.15, 0.85, n)
    y = (rng.uniform(size=n) < q).astype(int)
    z = np.log(q / (1 - q))
    sd = rng.uniform(0.0, 0.8, n)                       # per-pair noise level, in log-odds
    split = rng.normal(0, 1, n) * sd
    common = rng.normal(0, 1, n) * (sd if effect else 0.4)
    p_k, p_p = _sig(z + common + split / 2), _sig(z + common - split / 2)
    return pd.DataFrame({
        "pair_id": [f"p{i}" for i in range(n)], "event_id": [f"e{i // 3}" for i in range(n)],
        "category": "politics", "cluster": rng.integers(0, days, n), "s": 0.0,
        "closed_early": False, "price_kalshi": p_k, "price_polymarket": p_p,
        "n_trades_kalshi": 10, "n_trades_polymarket": 10,
        "dollar_volume_kalshi": rng.lognormal(8, 1, n), "dollar_volume_polymarket": rng.lognormal(8, 1, n),
        "y": y,
    })


def test_disagreement_is_symmetric_and_a_range():
    assert XV.disagreement([0.40, 0.46]) == pytest.approx(0.06)
    assert XV.disagreement([0.46, 0.40]) == pytest.approx(0.06)
    assert XV.disagreement([0.40, 0.55, 0.47]) == pytest.approx(0.15)   # 3 venues -> range
    assert np.isnan(XV.disagreement([0.40]))                            # no second venue
    assert np.isnan(XV.disagreement([0.40, np.nan]))


def test_cuts_cannot_see_outcomes():
    # fit_cuts takes one argument: the disagreement values. No outcome column
    # can be passed in, so the cut-offs cannot be tuned to the results.
    assert list(inspect.signature(XV.fit_cuts).parameters) == ["d"]
    cuts = XV.fit_cuts(np.arange(1, 101) / 1000)
    assert cuts == pytest.approx(np.quantile(np.arange(1, 101) / 1000, [0.25, 0.5, 0.75]))


def test_letters_are_monotone_with_ties_to_the_better_letter():
    cuts = [0.01, 0.02, 0.04]
    d = np.array([0.0, 0.01, 0.015, 0.02, 0.03, 0.04, 0.05, np.nan])
    assert list(XV.assign(d, cuts)) == ["A", "A", "B", "B", "C", "C", "D", "N"]
    # Repeated cut-offs (lots of identical gaps) just leave a letter empty.
    assert list(XV.assign([0.0, 0.01, 0.02], [0.01, 0.01, 0.01])) == ["A", "A", "D"]


def test_round_trip_to_json():
    g = XV.GradeXV1().fit([0.0, 0.01, 0.02, 0.05, 0.10])
    h = XV.GradeXV1.from_dict(g.to_dict())
    assert h.cuts == g.cuts and h.n_fit == 5
    assert list(h.grade([0.0, 0.2])) == ["A", "D"]


def test_both_venues_of_a_pair_get_the_same_letter():
    pairs = XV.add_disagreement(synthetic_pairs(400))
    rows = XV.to_rows(pairs, XV.GradeXV1().fit(pairs["d"]))
    assert len(rows) == 2 * len(pairs)
    assert (rows.groupby("pair_id")["grade_xv1"].nunique() == 1).all()
    # So every letter holds exactly half Kalshi rows and half Polymarket rows.
    mix = rows.groupby("grade_xv1")["venue"].value_counts(normalize=True)
    assert np.allclose(mix.values, 0.5)


def test_filters_keep_or_drop_a_pair_as_a_whole():
    pairs = synthetic_pairs(6)
    pairs.loc[0, "closed_early"] = True                                  # D6 rule
    pairs.loc[1, ["price_kalshi", "price_polymarket"]] = [0.01, 0.03]    # average 2%: decided
    pairs.loc[2, ["price_kalshi", "price_polymarket"]] = [0.04, 0.12]    # average 8%: stays
    pairs.loc[3, "n_trades_polymarket"] = 2                              # too few trades
    kept = XV.eligible_pairs(pairs)["pair_id"].tolist()
    assert kept == ["p2", "p4", "p5"]


def _primary(rows, n_boot=400):
    """The pre-registered primary statistic: price-matched Brier gap D - A on
    CONSENSUS rows (one per pair), with a day-clustered CI."""
    return cluster_bootstrap(rows, "cluster", lambda d: matched_gap(d, "grade_xv1"),
                             n_boot=n_boot, seed=0)


def _prepare(effect, seed, n=2400):
    pairs = XV.add_disagreement(XV.eligible_pairs(synthetic_pairs(n, effect=effect, seed=seed, days=400)))
    g = XV.GradeXV1().fit(pairs["d"])
    return XV.to_consensus_rows(pairs, g), XV.to_rows(pairs, g)


def test_planted_effect_is_detected():
    # 8,000 pairs: the gap between a noisy and a calm question's consensus is
    # small next to the coin-flip noise of single outcomes, as it will be in
    # real data. (The census in the plan says how many real pairs exist.)
    cons, _ = _prepare(effect=1.0, seed=0, n=8000)
    assert len(cons) == cons["pair_id"].nunique()        # one row per pair
    assert _primary(cons)["ci"][0] > 0


def test_null_is_not_detected_on_the_consensus():
    cons, _ = _prepare(effect=0.0, seed=1)
    b = _primary(cons)
    assert b["ci"][0] <= 0 <= b["ci"][1]


def test_per_venue_rows_show_a_gap_even_under_the_null():
    # Same null data: per-venue rows DO show grade D as worse, purely because
    # two prices a gap apart cannot both be close to the truth. This is why
    # the per-venue test is secondary and is read next to the floor.
    cons, rows = _prepare(effect=0.0, seed=1)
    w = {"kalshi": 0.5, "polymarket": 0.5}
    per_venue = cluster_bootstrap(rows, "cluster", lambda d: matched_gap(d, "grade_xv1", weights=w),
                                  n_boot=400, seed=0)
    assert per_venue["ci"][0] > 0
    assert XV.mechanical_floor(rows) > 0


def test_mechanical_floor_arithmetic():
    # Gaps of 0.02 (grade A) and 0.10 (grade D): floor = (0.05^2) - (0.01^2).
    rows = pd.DataFrame({"pair_id": ["a", "a", "b", "b"], "d": [0.02, 0.02, 0.10, 0.10],
                         "grade_xv1": ["A", "A", "D", "D"]})
    assert XV.mechanical_floor(rows) == pytest.approx(0.05 ** 2 - 0.01 ** 2)


def test_more_liquid_gap_sign():
    # Two pairs; in both the higher-volume venue is exactly right.
    rows = pd.DataFrame({
        "pair_id": ["a", "a", "b", "b"], "dollar_volume": [10, 1000, 5, 50],
        "brier": [0.30, 0.10, 0.20, 0.05],
    })
    assert XV.more_liquid_gap(rows) == pytest.approx(((0.30 - 0.10) + (0.20 - 0.05)) / 2)


def test_frozen_statistics_point_the_right_way():
    pairs = XV.add_disagreement(XV.eligible_pairs(synthetic_pairs(8000, effect=1.0, seed=0, days=400)))
    # A 12-hour-later price for H6: noisier questions move more.
    rng = np.random.default_rng(5)
    lo = np.log(pairs[["price_kalshi", "price_polymarket"]] / (1 - pairs[["price_kalshi", "price_polymarket"]]))
    step = rng.normal(0, 1, len(pairs)) * (0.05 + pairs["d"].values * 3)
    pairs["price_next_kalshi"] = _sig(lo["price_kalshi"].values + step)
    pairs["price_next_polymarket"] = _sig(lo["price_polymarket"].values + step)
    cons = XV.to_consensus_rows(pairs, XV.GradeXV1().fit(pairs["d"]))
    cons["grade_vol"] = XV.volume_grade(pairs)       # volume is pure noise in this data
    assert XV.h1_primary(cons) > 0
    assert XV.h1s_spearman(cons) > 0
    assert XV.h6_move(cons) > 0
    assert XV.h2_beats_volume(cons) > 0
    # Plain-average sensitivity column exists and is close to the pool.
    assert (cons["price_mean"] - cons["price"]).abs().max() < 0.1


def test_volume_grade_gives_a_to_the_busiest_pairs():
    pairs = pd.DataFrame({"dollar_volume_kalshi": [1, 10, 100, 1000, 10000, 100000, 1e6, 1e7],
                          "dollar_volume_polymarket": [0] * 8})
    g = XV.volume_grade(pairs)
    assert g[0] == "D" and g[-1] == "A"
    assert list(g) == sorted(g, reverse=True)


def test_identical_gaps_get_the_same_letter_despite_float_noise():
    # 0.53 - 0.52 and 0.52 - 0.51 are both 1 point, but floating point stores
    # them slightly differently. Deviation X7: they must get the same letter.
    d = [abs(0.53 - 0.52), abs(0.52 - 0.51), abs(0.31 - 0.30), 0.0, 0.05]
    cuts = XV.fit_cuts(d)
    letters = XV.assign(d, cuts)
    assert len(set(letters[:3])) == 1
