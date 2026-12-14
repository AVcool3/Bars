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
