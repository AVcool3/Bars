"""The whole Phase 0 pipeline on synthetic markets with a planted effect.

Thin synthetic markets have noisier prices, so the pipeline MUST report that
grade-D markets are worse (H1, H1b, H3 pass) and produce every field the
frontend reads. If this fails, real-data results cannot be trusted.
"""
import json

import numpy as np
import pandas as pd
import pytest

from bars import phase0
from bars.features import price_at, snapshot_features
from bars.sim.synthetic import panel


@pytest.fixture(scope="module")
def synthetic_dataset():
    # noise_scale=1.6: a strong planted effect, so this tests the plumbing, not statistical luck.
    meta, tapes = panel(2500, seed=3, noise_scale=1.6)
    rng = np.random.default_rng(3)
    rows = []
    for r in meta.to_dict("records"):
        t = tapes[r["ticker"]]
        f = snapshot_features(t, r["s"], r["venue"])
        rows.append({"venue": r["venue"], "ticker": r["ticker"],
                     "category": rng.choice(["politics", "macro"]),
                     "cluster": r["event"], "close": r["close_time"] + rng.uniform(0, 1e6), "s": r["s"],
                     "y": r["y"], "price_next": price_at(t, r["close_time"]), "mid": np.nan, **f})
    return pd.DataFrame(rows)


def test_pipeline_finds_the_planted_effect_and_writes_the_contract(synthetic_dataset, tmp_path):
    res, models = phase0.evaluate(synthetic_dataset, n_boot=300, n_perm=200, log=lambda *a: None)
    h = {x["id"]: x for x in res["hypotheses"]}
    assert h["H1"]["passed"] and h["H1b"]["passed"] and h["H3"]["passed"]
    assert set(h) == {"H1", "H1b", "H1c", "H2", "H3", "H4"}
    # Contract the frontend relies on.
    for key in ("status", "n_markets", "hypotheses", "by_grade", "permutation", "reliability", "coverage",
                "by_category", "notes"):
        assert key in res
    assert [g["grade"] for g in res["by_grade"]["grade_v0"]] == ["A", "B", "C", "D"]
    phase0.write(res, models, tmp_path / "reports", tmp_path / "models")
    json.loads((tmp_path / "reports" / "phase0_results.json").read_text())
    frozen = json.loads((tmp_path / "models" / "grade_v0.json").read_text())
    assert {"grade_v0", "conformal", "bands"} <= set(frozen)


def test_split_is_by_time_within_each_venue(synthetic_dataset):
    tr, te = phase0.split(phase0.eligible(synthetic_dataset))
    for v in tr.venue.unique():
        assert tr[tr.venue == v].close.max() <= te[te.venue == v].close.min()
