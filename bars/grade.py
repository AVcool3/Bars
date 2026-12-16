"""The grades: v0 (fixed rule), volume-only baseline, v1 (fitted model).

All three share one interface:

    g = GradeV0().fit(train_df)      # learns only from training markets
    g.score(df)  -> higher = more trustworthy
    g.grade(df)  -> "A" (best) ... "D" (worst)
    g.to_dict() / from_dict()        # frozen as JSON for the API

``df`` is a table with one row per market: the columns from
``bars.features.snapshot_features`` plus ``venue``.

Grade v0 is exactly the rule written in docs/PREREGISTRATION.md, chosen before
any data was seen: an average of within-venue z-scores, with signs fixed in
advance (``V0_SIGNS``). Missing values (e.g. no Roll spread with < 4 trades)
are filled with the training median for that venue (close to, but not
exactly, a z-score of 0), so in the BACKTEST a missing measure barely helps
or hurts. The live API does NOT rely on that imputation: it calls
``GradeV0.missing_inputs`` first and gives no tier at all when any input the
model uses is missing (bars/live.py), because a tier built partly from
made-up medians would describe a market we have not actually measured.

The letter is now presented as a purely descriptive **liquidity tier**: three
pre-registered tests found it does not predict which prices end up wrong.

Grades are training-set quartiles of the score **within each venue**, so
"A" means "top quarter of this venue's markets", consistent with the
within-venue z-scores.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

GRADES = ["A", "B", "C", "D"]

# +1: more is more trustworthy; -1: more is less trustworthy.
V0_SIGNS = {
    "log_dollar_volume": +1,
    "log_trades": +1,
    "log_staleness": -1,
    "log_amihud": -1,
    "roll_spread": -1,
    "quoted_spread": -1,        # Kalshi only (NaN elsewhere -> ignored)
    "concentration": -1,
}


def _quartile_grades(score: np.ndarray, cuts: list[float]) -> np.ndarray:
    """cuts = [q25, q50, q75] of the training score. Top quarter -> A."""
    s = np.asarray(score, float)
    out = np.full(len(s), "D", dtype=object)
    out[s >= cuts[0]] = "C"
    out[s >= cuts[1]] = "B"
    out[s >= cuts[2]] = "A"
    return out


class _VenueQuartiles:
    """Shared machinery: per-venue quartile cut points of a score."""

    def _fit_cuts(self, df: pd.DataFrame, score: np.ndarray):
        self.cuts = {}
        for v, idx in df.groupby("venue").groups.items():
            s = score[df.index.get_indexer(idx)]
            self.cuts[v] = [float(np.nanquantile(s, q)) for q in (0.25, 0.5, 0.75)]

    def grade(self, df: pd.DataFrame) -> np.ndarray:
        score = self.score(df)
        out = np.empty(len(df), dtype=object)
        for v in df["venue"].unique():
            m = (df["venue"] == v).values
            out[m] = _quartile_grades(score[m], self.cuts[v])
        return out


class GradeV0(_VenueQuartiles):
    name = "grade_v0"

    def fit(self, train: pd.DataFrame) -> "GradeV0":
        train = train.reset_index(drop=True)
        self.stats = {}
        for v, g in train.groupby("venue"):
            self.stats[v] = {}
            for f in V0_SIGNS:
                x = g[f].replace([np.inf, -np.inf], np.nan)
                if x.notna().sum() >= 10 and x.std() > 0:
                    self.stats[v][f] = {"median": float(x.median()), "mean": float(x.mean()),
                                        "std": float(x.std())}
        self._fit_cuts(train, self.score(train))
        return self

    def score(self, df: pd.DataFrame) -> np.ndarray:
        df = df.reset_index(drop=True)
        out = np.full(len(df), np.nan)
        for v in df["venue"].unique():
            m = (df["venue"] == v).values
            zs = []
            for f, st in self.stats.get(v, {}).items():
                x = df.loc[m, f].replace([np.inf, -np.inf], np.nan).fillna(st["median"]).values
                zs.append(V0_SIGNS[f] * (x - st["mean"]) / st["std"])
            out[m] = np.mean(zs, axis=0) if zs else 0.0
        return out

    def inputs(self, venue: str) -> list[str]:
        """The feature columns this model actually uses for ``venue``.

        Only features with enough spread in training (see ``fit``) get stats,
        so e.g. ``quoted_spread`` is used for Kalshi but not Polymarket.
        """
        return list(self.stats.get(venue, {}))

    def missing_inputs(self, row: dict) -> list[str]:
        """Inputs used for this row's venue that are missing, NaN or infinite.

        ``score`` would silently replace these with the training median; the
        live API uses this list to refuse a tier instead. Does not change
        ``score``/``grade`` (the frozen backtest depends on them).
        """
        out = []
        for f in self.inputs(row.get("venue")):
            x = row.get(f)
            try:
                ok = x is not None and bool(np.isfinite(float(x)))
            except (TypeError, ValueError):
                ok = False
            if not ok:
                out.append(f)
        return out

    def contributions(self, row: dict) -> dict:
        """Signed z-score of each input for one market (for "why this grade")."""
        st = self.stats.get(row["venue"], {})
        out = {}
        for f, s in st.items():
            x = row.get(f)
            x = s["median"] if x is None or not np.isfinite(x) else x
            out[f] = float(V0_SIGNS[f] * (x - s["mean"]) / s["std"])
        return out

    def to_dict(self) -> dict:
        return {"name": self.name, "signs": V0_SIGNS, "stats": self.stats, "cuts": self.cuts}

    @classmethod
    def from_dict(cls, d: dict) -> "GradeV0":
        g = cls()
        g.stats, g.cuts = d["stats"], d["cuts"]
        return g


class VolumeOnly(_VenueQuartiles):
    """Baseline: quartiles of dollar volume, the simplest "liquidity check"."""
    name = "volume_only"

    def fit(self, train: pd.DataFrame) -> "VolumeOnly":
        train = train.reset_index(drop=True)
        self._fit_cuts(train, self.score(train))
        return self

    def score(self, df: pd.DataFrame) -> np.ndarray:
        return df["log_dollar_volume"].fillna(0).values.astype(float)


class GradeV1(_VenueQuartiles):
    """Exploratory: gradient-boosted model of squared error.

    Predicts (p - y)² from all features plus p(1-p); the score is minus the
    predicted *excess* error, so a higher score is still better. Trained on the
    training period only (see the pre-registration: exploratory, not used for
    the pass/fail decision).
    """
    name = "grade_v1"
    COLS = ["log_dollar_volume", "log_trades", "log_staleness", "log_amihud", "roll_spread",
            "quoted_spread", "volatility", "thin_hours_share", "weekend_share", "concentration",
            "washlike_share", "dist_from_half"]

    def _X(self, df):
        X = df[self.COLS].replace([np.inf, -np.inf], np.nan).copy()
        X["pq"] = df["price"] * (1 - df["price"])
        X["is_kalshi"] = (df["venue"] == "kalshi").astype(float)
        return X.values.astype(float)

    def fit(self, train: pd.DataFrame, y_col: str = "y", seed: int = 0) -> "GradeV1":
        from sklearn.ensemble import HistGradientBoostingRegressor
        train = train.reset_index(drop=True)
        target = (train["price"] - train[y_col]) ** 2
        self.model = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
                                                   min_samples_leaf=30, l2_regularization=1.0,
                                                   random_state=seed)
        self.model.fit(self._X(train), target)
        self._fit_cuts(train, self.score(train))
        return self

    def score(self, df: pd.DataFrame) -> np.ndarray:
        df = df.reset_index(drop=True)
        pq = (df["price"] * (1 - df["price"])).values
        return -(self.model.predict(self._X(df)) - pq)
