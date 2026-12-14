"""The 2025 history extension (deviation D7) on synthetic markets.

These check the plumbing of bars/extension.py before any real 2025 result:
* the frozen grade reproduces the original Phase 0 numbers exactly,
* pooling adds the two sets together without double-counting,
* markets already in the original data are dropped from the extension,
* only politics + macro markets count,
* nothing is refit (the saved models are not touched).
"""
import copy

import pandas as pd
import pytest

from bars import extension as X
from bars import phase0
from bars.sim.synthetic import phase0_dataset

QUIET = dict(log=lambda *a: None)


@pytest.fixture(scope="module")
def setup():
    # Original "Phase 0" run on one synthetic panel (strong planted effect).
    original = phase0_dataset(2500, seed=3, noise_scale=1.6)
    res, models = phase0.evaluate(original, n_boot=200, n_perm=50, **QUIET)
    # A separate "2025" panel. Synthetic tickers and clusters repeat between
    # seeds, so give them their own names, as real 2025 markets would have.
    ext = phase0_dataset(1500, seed=99, noise_scale=1.6)
    ext["ticker"] = "x-" + ext["ticker"].astype(str)
    ext["cluster"] = "x-" + ext["cluster"].astype(str)
    return original, res, models, ext


def test_frozen_grade_reproduces_the_original_h1(setup):
    original, res, models, _ = setup
    orig = X.original_focus_test(original, models)
    again = X.evaluate_set(orig, models, n_boot=100, with_coverage=False)
    assert again["hypotheses"][0]["estimate"] == pytest.approx(res["hypotheses"][0]["estimate"], abs=1e-12)


def test_pooled_counts_add_up_and_the_planted_effect_is_found(setup):
    original, _, models, ext = setup
    out = X.run(ext, original, models, n_boot=300)
    e, o, p = out["extension"], out["original_test"], out["pooled"]
    assert p["n"] == e["n"] + o["n"]
    assert p["days"] == e["days"] + o["days"]           # no shared days in this setup
    assert out["overlap_dropped"] == 0
    assert sum(p["venue_weights"].values()) == pytest.approx(1.0)
    assert [h["id"] for h in p["hypotheses"]] == ["H1", "H1b", "H1c", "H2"]
    assert all("mde" in h for h in p["hypotheses"])
    # The planted effect is strong, so the pre-registered decision must pass,
    # and pooling must give a tighter interval than the original set alone.
    assert out["primary_passed"] is True
    width = lambda h: h["ci"][1] - h["ci"][0]
    assert width(p["hypotheses"][0]) < width(o["hypotheses"][0])
    assert {c["grade"] for c in e["coverage"]} <= {"A", "B", "C", "D"}


def test_markets_already_in_the_original_data_are_dropped(setup):
    original, _, models, ext = setup
    # Put 40 eligible original markets into the "2025" table as well.
    dup = phase0.eligible(original)
    dup = dup[dup.category.isin(phase0.FOCUS)].head(40)
    both = pd.concat([ext, dup], ignore_index=True)
    graded, n_overlap = X.extension_focus(both, original, models)
    assert n_overlap == 40
    assert not set(graded.ticker) & set(dup.ticker)


def test_only_politics_and_macro_count(setup):
    original, _, models, ext = setup
    other = ext.copy()
    other["category"] = "other"
    other["ticker"] = "o-" + other["ticker"].astype(str)
    graded, _ = X.extension_focus(pd.concat([ext, other], ignore_index=True), original, models)
    assert set(graded.category) <= {"politics", "macro"}
    assert not graded.ticker.str.startswith("o-").any()


def test_nothing_is_refit(setup):
    original, _, models, ext = setup
    before = copy.deepcopy(models)
    X.run(ext, original, models, n_boot=50)
    assert models == before


def test_report_renders(setup):
    """The markdown report from scripts/run_extension2025.py renders from a real result dict."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "run_ext", Path(__file__).resolve().parents[1] / "scripts" / "run_extension2025.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    original, _, models, ext = setup
    md = mod.md_report(X.run(ext, original, models, n_boot=50))
    assert "Pooled (the decision)" in md and "| H1 |" in md and "Independent days" in md
