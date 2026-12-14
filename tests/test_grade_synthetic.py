"""End-to-end on synthetic markets with a known truth.

If the grade cannot find the planted effect here (thin markets have noisier
prices), the pipeline is broken and real-data results mean nothing.
"""
import numpy as np
import pandas as pd
import pytest

from bars.features import snapshot_features
from bars.grade import GRADES, GradeV0, VolumeOnly
from bars.metrics.calibration import brier, calibration_slope, excess_brier, price_matched_gap
from bars.sim.synthetic import panel


@pytest.fixture(scope="module")
def table():
    meta, tapes = panel(1600, seed=11)
    rows = []
    for r in meta.to_dict("records"):
        f = snapshot_features(tapes[r["ticker"]], r["s"], r["venue"])
        rows.append({**r, **f})
    df = pd.DataFrame(rows)
    return df[df.price.between(0.05, 0.95)].reset_index(drop=True)


def test_grade_v0_separates_thin_from_deep_markets(table):
    train, test = table.iloc[:800], table.iloc[800:].reset_index(drop=True)
    g = GradeV0().fit(train)
    test = test.assign(grade=g.grade(test), eb=excess_brier(test.price, test.y))
    # Depth (the planted truth) must fall from A to D...
    depth = test.groupby("grade").depth.median()
    assert depth["A"] > depth["B"] > depth["C"] > depth["D"]
    # ...and D must be clearly worse than A in excess Brier.
    eb = test.groupby("grade").eb.mean()
    assert eb["D"] - eb["A"] > 0.02
    # The robustness measures added in deviation D2 must agree.
    test = test.assign(brier=brier(test.price, test.y))
    assert price_matched_gap(test, "grade") > 0.02
    slope_a = calibration_slope(test[test.grade == "A"].price, test[test.grade == "A"].y)[1]
    slope_d = calibration_slope(test[test.grade == "D"].price, test[test.grade == "D"].y)[1]
    assert slope_d < slope_a


def test_training_grades_are_quartiles(table):
    g = GradeV0().fit(table)
    share = pd.Series(g.grade(table)).value_counts(normalize=True)
    for grade in GRADES:
        assert share[grade] == pytest.approx(0.25, abs=0.03)


def test_frozen_grade_round_trips_through_json(table):
    import json
    g = GradeV0().fit(table)
    g2 = GradeV0.from_dict(json.loads(json.dumps(g.to_dict())))
    assert (g.grade(table) == g2.grade(table)).all()


def test_volume_only_baseline_runs(table):
    v = VolumeOnly().fit(table)
    assert set(v.grade(table)) == set(GRADES)
