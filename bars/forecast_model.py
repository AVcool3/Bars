"""Study 3: a trained model that turns a market price into a better probability.

The plan is fixed in docs/PREREG_MODEL.md. This module holds the pieces the
runner (scripts/run_forecast_model.py) puts together:

1. ``load_windows``  - the training window (2025 - Q1 2026) and the holdout
                       (Apr - Dec 2026), with Phase 0's eligibility filter.
2. ``feature_frame`` - the ONLY columns a model may see (all known 24 h
                       before close). Never the outcome or anything after.
3. ``Recal``         - baseline B1: logistic regression of y on logit(price).
4. ``Model``         - the trained model M: either gradient-boosted trees or
                       an L2 logistic regression, picked by walk-forward.
5. ``brier_gain``    - the score: how much lower M's Brier score is than a
                       baseline's (positive = M is better).

If you want to change something later, the usual places are:
- FEATURES: add or drop an input (it must be known at the snapshot time).
- GRID: the candidate settings tried in the walk-forward.
Changing either after the holdout is scored means a new pre-registration.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from bars import phase0 as P

# ---------------------------------------------------------------------------
# 1. Data windows
# ---------------------------------------------------------------------------

# Unix seconds. Training = markets closing before 1 Apr 2026 (the ext2025 file
# also holds 9 markets that close at exactly 2026-04-01 00:00 UTC; the plan puts
# them in the last training fold). Holdout = the Phase 0 file.
CATEGORIES = ("politics", "macro")


def load_windows(data_dir: Path = Path("data")) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (train, holdout) after the pre-registered filters (§1)."""
    def prep(name: str) -> pd.DataFrame:
        d = P.eligible(pd.read_parquet(data_dir / f"{name}_dataset.parquet"))
        d = d[d.category.isin(CATEGORIES)].reset_index(drop=True)
        d["quarter"] = pd.to_datetime(d["close"], unit="s", utc=True).dt.tz_localize(None).dt.to_period("Q").astype(str)
        return d
    return prep("ext2025"), prep("phase0")


# ---------------------------------------------------------------------------
# 2. Features (§2 of the plan)
# ---------------------------------------------------------------------------

# Numeric inputs taken as they are from the dataset.
NUMERIC = ["log_dollar_volume", "log_trades", "log_staleness", "log_amihud", "roll_spread",
           "quoted_spread", "volatility", "thin_hours_share", "weekend_share", "concentration",
           "top5_wallet_share", "washlike_share", "dist_from_half", "final_hour_share",
           "last_vs_vwap", "new_wallet_share"]
# Inputs we compute from dataset columns.
DERIVED = ["logit_price", "log_unique_wallets", "is_polymarket", "is_macro"]
FEATURES = DERIVED + NUMERIC

# Columns that must NEVER reach a model: the outcome and anything measured after
# the snapshot. tests/test_forecast_model.py checks none of these is in FEATURES.
FORBIDDEN = {"y", "price_next", "volume_lifetime", "actual_close", "closed_early", "ticker", "event"}

EPS = 1e-4  # keeps logit finite (prices are already 0.05-0.95 after filtering)


def logit(p) -> np.ndarray:
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def feature_frame(d: pd.DataFrame) -> pd.DataFrame:
    """Build the model's input table. Missing values stay NaN here."""
    X = pd.DataFrame(index=d.index)
    X["logit_price"] = logit(d["price"])
    X["log_unique_wallets"] = np.log1p(d["unique_wallets"].astype(float))
    X["is_polymarket"] = (d["venue"] == "polymarket").astype(float)
    X["is_macro"] = (d["category"] == "macro").astype(float)
    for c in NUMERIC:
        X[c] = d[c].astype(float).replace([np.inf, -np.inf], np.nan)
    return X[FEATURES]


# ---------------------------------------------------------------------------
# 3. Baseline B1: recalibrated market price
# ---------------------------------------------------------------------------

class Recal:
    """y ~ logit(price). Learns the market's average bias (e.g. long shots) and nothing else."""

    def fit(self, d: pd.DataFrame) -> "Recal":
        from sklearn.linear_model import LogisticRegression
        # Large C = almost no shrinkage: this is plain Platt scaling.
        self.lr = LogisticRegression(C=1e6, max_iter=1000).fit(logit(d["price"]).reshape(-1, 1), d["y"])
        return self

    def predict(self, d: pd.DataFrame) -> np.ndarray:
        return self.lr.predict_proba(logit(d["price"]).reshape(-1, 1))[:, 1]


# ---------------------------------------------------------------------------
# 4. The trained model M
# ---------------------------------------------------------------------------

# Every candidate tried in the walk-forward (§3). Order is fixed so ties break
# the same way every run (first one listed wins a tie).
GRID: list[dict] = (
    [{"family": "trees", "learning_rate": lr, "max_depth": md, "max_iter": it, "l2": l2}
     for lr in (0.03, 0.1) for md in (2, 3) for it in (100, 300) for l2 in (0.0, 1.0)]
    + [{"family": "linear", "C": c} for c in (0.01, 0.1, 1.0)]
)
SEED = 0


@dataclass
class Model:
    """One candidate. ``fit`` on training rows, ``predict`` returns P(YES)."""
    params: dict
    _est: object = field(default=None, repr=False)
    _med: pd.Series | None = field(default=None, repr=False)
    _mu: pd.Series | None = field(default=None, repr=False)
    _sd: pd.Series | None = field(default=None, repr=False)

    def _linear_X(self, X: pd.DataFrame) -> np.ndarray:
        # Linear model can't take NaN: fill with the TRAINING median, add a
        # 0/1 "was missing" column, then standardize with TRAINING mean/sd.
        miss = X.isna().astype(float).add_suffix("_missing")
        Z = (X.fillna(self._med) - self._mu) / self._sd
        return np.hstack([Z.values, miss.values])

    def fit(self, d: pd.DataFrame) -> "Model":
        X, y = feature_frame(d), d["y"].values
        p = self.params
        if p["family"] == "trees":
            from sklearn.ensemble import HistGradientBoostingClassifier
            self._est = HistGradientBoostingClassifier(
                learning_rate=p["learning_rate"], max_depth=p["max_depth"], max_iter=p["max_iter"],
                l2_regularization=p["l2"], min_samples_leaf=50, early_stopping=False, random_state=SEED,
            ).fit(X.values, y)  # trees handle NaN natively
        else:
            from sklearn.linear_model import LogisticRegression
            self._med = X.median()
            self._mu = X.fillna(self._med).mean()
            self._sd = X.fillna(self._med).std().replace(0, 1.0).fillna(1.0)
            self._est = LogisticRegression(C=p["C"], max_iter=5000).fit(self._linear_X(X), y)
        return self

    def predict(self, d: pd.DataFrame) -> np.ndarray:
        X = feature_frame(d)
        if self.params["family"] == "trees":
            return self._est.predict_proba(X.values)[:, 1]
        return self._est.predict_proba(self._linear_X(X))[:, 1]


# ---------------------------------------------------------------------------
# 5. Scores
# ---------------------------------------------------------------------------

def brier(f, y) -> np.ndarray:
    """Per-market Brier score (lower is better)."""
    return (np.asarray(f, float) - np.asarray(y, float)) ** 2


def brier_gain(baseline, model, y) -> float:
    """mean[BS(baseline) - BS(model)]. Positive = the model is more accurate."""
    return float(np.mean(brier(baseline, y) - brier(model, y)))


def log_loss(f, y) -> float:
    f = np.clip(np.asarray(f, float), 1e-6, 1 - 1e-6)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(f) + (1 - y) * np.log(1 - f)))


# Walk-forward folds inside the training window (§4): test quarter -> train on all earlier.
FOLDS = [("2025Q3",), ("2025Q4",), ("2026Q1", "2026Q2")]


def walk_forward(train: pd.DataFrame, params: dict) -> list[dict]:
    """Score one candidate on each fold. Returns one dict per fold."""
    out = []
    for test_q in FOLDS:
        first = min(test_q)
        tr = train[train.quarter < first]
        te = train[train.quarter.isin(test_q)]
        rec = Recal().fit(tr)
        m = Model(params).fit(tr)
        pm, pr = m.predict(te), rec.predict(te)
        out.append({"test": "+".join(test_q), "n_train": len(tr), "n_test": len(te),
                    "gain_vs_recal": brier_gain(pr, pm, te.y), "gain_vs_market": brier_gain(te.price, pm, te.y),
                    "recal_vs_market": brier_gain(te.price, pr, te.y)})
    return out


def fingerprint(paths: list[Path]) -> str:
    """sha256 over the named files, in order; used to freeze code + model."""
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()


def dumps(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, default=float)
