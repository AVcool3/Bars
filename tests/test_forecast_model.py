"""Tests for Study 3 (bars/forecast_model.py, scripts/run_forecast_model.py).

All on synthetic data: these check the plumbing (no leakage, the scores'
signs, the one-run guard), not the real result.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from bars import forecast_model as F  # noqa: E402
import run_forecast_model as RF  # noqa: E402


def synth(n=600, seed=0, quarters=("2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1")):
    """Markets whose price is a noisy, long-shot-biased version of the truth."""
    rng = np.random.default_rng(seed)
    q = rng.uniform(0.05, 0.95, n)
    price = np.clip(0.5 + 0.8 * (q - 0.5) + rng.normal(0, 0.03, n), 0.05, 0.95)
    d = pd.DataFrame({
        "venue": rng.choice(["kalshi", "polymarket"], n), "category": rng.choice(["politics", "macro"], n),
        "cluster": [f"day:{i % 90}" for i in range(n)], "price": price, "y": (rng.uniform(size=n) < q).astype(int),
        "unique_wallets": rng.integers(1, 50, n).astype(float), "quarter": rng.choice(quarters, n),
    })
    for c in F.NUMERIC:
        d[c] = rng.normal(size=n)
    d.loc[d.venue == "kalshi", ["top5_wallet_share", "washlike_share"]] = np.nan  # wallet data is Polymarket-only
    return d


def test_no_forbidden_columns_reach_the_model():
    assert not (set(F.FEATURES) & F.FORBIDDEN)
    X = F.feature_frame(synth(50).assign(price_next=0.5, volume_lifetime=1.0))
    assert list(X.columns) == F.FEATURES
    assert "price_next" not in X and "y" not in X


def test_brier_gain_sign():
    y = np.array([1, 0])
    assert F.brier_gain([0.5, 0.5], [0.9, 0.1], y) > 0  # model closer to outcomes -> positive
    assert F.brier_gain([0.9, 0.1], [0.5, 0.5], y) < 0


def test_recal_learns_the_long_shot_bias():
    d = synth(3000)
    gain = F.brier_gain(d.price, F.Recal().fit(d).predict(d), d.y)
    assert gain > 0  # undoing the compression helps in-sample


@pytest.mark.parametrize("params", [F.GRID[0], F.GRID[-1]])
def test_both_families_fit_with_missing_values(params):
    d = synth(400)
    p = F.Model(params).fit(d).predict(d)
    assert p.shape == (400,) and np.all((p >= 0) & (p <= 1))


def test_walk_forward_trains_only_on_earlier_quarters():
    d = synth(800)
    folds = F.walk_forward(d, F.GRID[-1])
    assert [f["test"] for f in folds] == ["2025Q3", "2025Q4", "2026Q1+2026Q2"]
    n_q = d.quarter.value_counts()
    assert folds[0]["n_train"] == n_q["2025Q1"] + n_q["2025Q2"]


def test_confirm_refuses_without_matching_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setattr(RF, "SHA", tmp_path / "none.sha256")
    monkeypatch.setattr(RF, "HOLD", tmp_path / "hold.json")
    with pytest.raises(SystemExit, match="Fingerprint"):
        RF.confirm()


def test_confirm_refuses_second_run(tmp_path, monkeypatch):
    hold = tmp_path / "hold.json"
    hold.write_text("{}")
    monkeypatch.setattr(RF, "HOLD", hold)
    with pytest.raises(SystemExit, match="already"):
        RF.confirm()
