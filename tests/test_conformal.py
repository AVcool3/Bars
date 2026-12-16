"""Error bars: coverage guarantees and honest behaviour with little data."""
import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bars.metrics.conformal import CalibrationBands, MondrianConformal


def test_mondrian_conformal_covers_90_percent_per_group_and_is_wider_for_noisy_groups():
    rng = np.random.default_rng(0)
    cover = {"A": [], "D": []}
    widths = {"A": [], "D": []}
    for trial in range(200):
        sd = {"A": 0.02, "D": 0.10}
        g_cal = np.repeat(["A", "D"], 200)
        r_cal = np.concatenate([rng.normal(0, sd["A"], 200), rng.normal(0, sd["D"], 200)])
        m = MondrianConformal(0.10).fit(r_cal, g_cal)
        for g in ("A", "D"):
            new = rng.normal(0, sd[g], 50)
            cover[g].append(np.mean(np.abs(new) <= m.q[g]))
            widths[g].append(2 * m.q[g])
    for g in ("A", "D"):
        assert 0.89 <= np.mean(cover[g]) <= 0.93      # guarantee: >= 0.90 on average
    assert np.mean(widths["D"]) > 4 * np.mean(widths["A"])


def test_conformal_refuses_to_promise_with_too_few_calibration_markets():
    m = MondrianConformal(0.10).fit([0.01, 0.02, 0.03], ["A", "A", "A"])
    assert m.q["A"] == float("inf")
    assert m.interval(0.4, "A") == (0.0, 1.0)


def test_conformal_round_trips_through_json_dict():
    m = MondrianConformal(0.1).fit(np.linspace(0, 1, 100), ["B"] * 100)
    assert MondrianConformal.from_dict(m.to_dict()).interval(0.5, "B") == m.interval(0.5, "B")


@settings(max_examples=100, deadline=None)
@given(st.floats(0, 1), st.floats(0, 2))
def test_intervals_stay_inside_0_1(center, q):
    m = MondrianConformal()
    m.q = {"A": q}
    lo, hi = m.interval(center, "A")
    assert 0 <= lo <= hi <= 1


def test_calibration_bands_use_the_grade_cell_or_say_they_pooled():
    rng = np.random.default_rng(1)
    p = rng.uniform(0.6, 0.7, 400)
    grades = np.array(["A"] * 300 + ["D"] * 100)
    y = np.where(grades == "A", rng.random(400) < 0.65, rng.random(400) < 0.40).astype(float)
    cb = CalibrationBands(min_n=150).fit(p, y, grades)
    a = cb.interval(0.65, "A")
    d = cb.interval(0.65, "D")
    assert not a["pooled"] and a["interval"][0] < 0.65 < a["interval"][1]
    assert d["pooled"]            # only 100 D markets < min_n -> falls back to all grades


def test_fit_ignores_nan_residuals():
    # A NaN used to count toward n and could be picked as the quantile.
    r = list(np.linspace(0.01, 0.10, 99)) + [np.nan] * 30
    m = MondrianConformal(0.10).fit(r, ["A"] * len(r))
    assert m.n["A"] == 99 and np.isfinite(m.q["A"])


def test_usable_interval_hides_tiny_cells_and_degenerate_ranges():
    m = MondrianConformal(0.10)
    m.q, m.n = {"A": 0.05, "B": 0.649, "S": 0.05, "I": float("inf")}, {"A": 300, "B": 285, "S": 10, "I": 300}
    lo, hi = m.usable_interval(0.6, "A")
    assert lo == pytest.approx(0.55) and hi == pytest.approx(0.65)
    assert m.usable_interval(0.6, "B") is None      # 0.6 +- 0.649 -> [0, 1]: says nothing
    assert m.usable_interval(0.6, "S") is None      # only 10 calibration markets
    assert m.usable_interval(0.6, "I") is None      # infinite q
    assert m.usable_interval(0.6, None) is None     # no tier -> no cell
    assert m.usable_interval(0.6, "Z") is None      # unknown cell
    # near the edge the clipped range is asymmetric but still shown
    assert m.usable_interval(0.97, "A") == pytest.approx((0.92, 1.0))


def test_shipped_model_a_grade_60pct_range_is_hidden():
    """The real models/grade_v0.json gives A-grade 60% -> 0-100%; the live path must hide it."""
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "models" / "grade_v0.json"
    if not path.exists():
        pytest.skip("no trained model file")
    m = MondrianConformal.from_dict(json.loads(path.read_text())["conformal"])
    if m.q.get("A", 0) < 0.6:
        pytest.skip("model was retrained; the degenerate case no longer applies")
    assert m.interval(0.6, "A") == (0.0, 1.0)
    assert m.usable_interval(0.6, "A") is None


def test_calibration_band_by_price_pools_all_grades():
    rng = np.random.default_rng(2)
    p = rng.uniform(0.6, 0.7, 400)
    grades = np.array(["A"] * 300 + ["D"] * 100)
    y = (rng.random(400) < 0.6).astype(float)
    cb = CalibrationBands().fit(p, y, grades)
    b = cb.by_price(0.65)
    assert b["pooled"] and b["n"] == 400 and b["observed"] == pytest.approx(y.mean())
    lo, hi = b["interval"]
    assert lo < b["observed"] < hi
    assert cb.by_price(0.15) is None                 # no past market in that bin
    assert cb.by_price(float("nan")) is None
