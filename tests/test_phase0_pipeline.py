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
from bars.sim.synthetic import phase0_dataset


@pytest.fixture(scope="module")
def synthetic_dataset():
    # noise_scale=1.6: a strong planted effect, so this tests the plumbing, not statistical luck.
    return phase0_dataset(2500, seed=3, noise_scale=1.6)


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


def test_frozen_model_transfers_to_a_new_panel(synthetic_dataset):
    """Train on one synthetic panel, apply frozen to a different one (different seed)."""
    from bars.sim.synthetic import phase0_dataset
    _, models = phase0.evaluate(synthetic_dataset, n_boot=100, n_perm=50, log=lambda *a: None)
    models = json.loads(json.dumps(models, default=float))      # exactly what the file holds
    new = phase0_dataset(1500, seed=99)
    out = phase0.evaluate_frozen(new, models, n_boot=300)
    h = {x["id"]: x for x in out["hypotheses"]}
    assert h["H1b"]["estimate"] > 0 and h["H1"]["estimate"] > 0
    assert sum(out["grade_counts"].values()) == out["n"]
