"""Grade XV1: the cross-venue agreement grade (Study 2).

The full plan, written before any cross-venue history was downloaded, is
docs/PREREG_CROSSVENUE.md. This file IS the frozen definition: the runner
refuses to run if its sha256 differs from reports/grade_xv1_code.sha256.
Change it only by writing a new, dated deviation into the plan first.

The idea in one line
--------------------
When the same question trades on Kalshi and Polymarket, look at how far
apart the two prices are 24 hours before the scheduled close. Close
together = grade A; far apart = grade D. The claim being tested is that the
CONSENSUS price of a grade-D question (the two venues pooled) turns out to
be less accurate than the consensus of a grade-A question, *at the same
displayed price*.

Why the consensus and not each venue's own price
------------------------------------------------
If two venues are 6 points apart, at least one of them is at least 3 points
away from ANY true probability. So "grade-D venue prices are further from
the truth" is partly guaranteed by arithmetic: averaged over the two venues,
squared distance from the truth is at least (gap/2)^2 more than for the
midpoint. That would make a per-venue test pass without the grade knowing
anything. The consensus has no such built-in term: disagreement can only
predict its error if disagreement signals real uncertainty about the
question. The per-venue version is still reported, next to this arithmetic
floor (``mechanical_floor``), because it is what a reader sees on one venue.

Why this design
---------------
* The grade belongs to the QUESTION (the pair), not to a venue. Kalshi's
  and Polymarket's prices for one question always get the same letter, so
  every grade holds exactly the same venue mix. Phase 0 had to correct for
  grade D being mostly one venue (review finding 3); here that cannot happen.
* Disagreement is measured in probability points (0.03 = 3 points), the
  unit a reader sees on screen. For more than two venues it is the range
  (highest minus lowest price); for two venues that is just the gap.
* The cut-offs between letters are the quartiles of disagreement across
  all eligible pairs. ``fit_cuts`` only ever sees disagreement values, never
  outcomes, so the cut-offs cannot be tuned to the results. They are saved
  to models/grade_xv1.json and committed before outcomes are joined.

What to edit if you want to experiment (as a NEW, separately registered
grade, not as XV1): ``disagreement`` (e.g. use log-odds instead of points),
``QUANTILES`` (e.g. tertiles), ``AGREE_WITHIN`` (the fixed fee band).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .metrics.calibration import price_matched_gap
from .metrics.consensus import logit_pool

GRADES = ("A", "B", "C", "D")

# Cut-offs are these quantiles of disagreement over the eligible pairs.
QUANTILES = (0.25, 0.50, 0.75)

# Secondary, fixed (not data-derived) threshold: two prices within 2 points
# of each other cannot be traded against each other profitably after
# Kalshi's ~2 cent fee, so "agree within fees" is a natural yes/no label.
AGREE_WITHIN = 0.02

# Eligibility, kept identical to Phase 0 (bars/phase0.py) where it applies.
P_MIN, P_MAX = 0.05, 0.95   # the pair's average price must be undecided
MIN_TRADES = 5              # each venue needs at least 5 trades in the look-back window
VENUES = ("kalshi", "polymarket")


# ---------------------------------------------------------------------------
# 1. The disagreement number
# ---------------------------------------------------------------------------
def disagreement(prices) -> float:
    """Range of the venues' prices in probability points (max - min).

    Two venues: |p_kalshi - p_polymarket|. NaN prices are ignored; fewer than
    two usable prices -> NaN (no second venue, so no grade).
    """
    p = np.asarray(prices, float)
    p = p[np.isfinite(p)]
    if len(p) < 2:
        return float("nan")
    return float(p.max() - p.min())


# ---------------------------------------------------------------------------
# 2. Cut-offs and letters
# ---------------------------------------------------------------------------
def _round(x) -> np.ndarray:
    """Round to 6 decimals (0.0001 of a point) before comparing with cut-offs.

    Without this, floating-point noise splits identical gaps: 0.53 - 0.52 is
    stored as 0.010000000000000009, which is "above" a 0.01 cut-off while
    0.52 - 0.51 may land exactly on it. Fixed as deviation X7, before any
    outcome was downloaded.
    """
    return np.round(np.asarray(x, float), 6)


def fit_cuts(d) -> list[float]:
    """Quartiles of disagreement. Takes ONLY disagreement values (no outcomes).

    That signature is the guarantee that the cut-offs are outcome-blind; a
    test checks it.
    """
    d = _round(d)
    d = d[np.isfinite(d)]
    if len(d) == 0:
        raise ValueError("no disagreement values to fit cut-offs on")
    return [float(q) for q in np.quantile(d, QUANTILES)]


def assign(d, cuts) -> np.ndarray:
    """Letter for each disagreement value. A value ON a cut-off gets the better letter.

    d <= cuts[0] -> A, <= cuts[1] -> B, <= cuts[2] -> C, otherwise D.
    If two cut-offs are equal (many identical gaps), the letter between them
    is simply empty; nothing breaks. NaN disagreement -> "N" (not graded).
    """
    d = _round(d)
    idx = np.searchsorted(_round(cuts), d, side="left")
    out = np.array(GRADES, dtype=object)[np.clip(idx, 0, 3)]
    out[~np.isfinite(d)] = "N"
    return out


@dataclass
class GradeXV1:
    """The frozen grade: just the three cut-offs plus where they came from."""
    cuts: list[float] = field(default_factory=list)
    n_fit: int = 0
    name: str = "grade_xv1"

    def fit(self, d) -> "GradeXV1":
        d = np.asarray(d, float)
        self.cuts = fit_cuts(d)
        self.n_fit = int(np.isfinite(d).sum())
        return self

    def grade(self, d) -> np.ndarray:
        return assign(d, self.cuts)

    def to_dict(self) -> dict:
        return {"name": self.name, "cuts": self.cuts, "n_fit": self.n_fit,
                "quantiles": list(QUANTILES), "agree_within": AGREE_WITHIN}

    @classmethod
    def from_dict(cls, m: dict) -> "GradeXV1":
        return cls(cuts=[float(c) for c in m["cuts"]], n_fit=int(m.get("n_fit", 0)),
                   name=m.get("name", "grade_xv1"))


# ---------------------------------------------------------------------------
# 3. From a table of matched pairs to rows the Phase 0 statistics understand
# ---------------------------------------------------------------------------
# A "pairs" table has one row per matched outcome (e.g. "Fed holds in March
# 2025" on both venues), with columns:
#   pair_id, event_id, category, cluster (UTC day of the anchor close),
#   s (snapshot time), closed_early (either venue stopped trading before s),
#   price_kalshi, price_polymarket, n_trades_kalshi, n_trades_polymarket,
#   dollar_volume_kalshi, dollar_volume_polymarket,
#   price_next_kalshi, price_next_polymarket (last trade before s + 12 h, for H6),
#   and y (the outcome, 0/1), which is added LAST, after the cut-offs are frozen.

# H6 looks this many hours past the snapshot (still 12 h before the close).
NEXT_H = 12

def eligible_pairs(pairs: pd.DataFrame) -> pd.DataFrame:
    """Pre-registered filters for a pair (both venues kept or both dropped).

    * neither venue closed before the snapshot (the D6 rule),
    * the AVERAGE of the two prices is undecided (5%-95%), so a pair where
      one venue says 4% and the other 12% stays in (that gap is the signal),
    * each venue had at least 5 trades in the look-back window.
    """
    mean_p = pairs[["price_kalshi", "price_polymarket"]].mean(axis=1, skipna=False)
    keep = (~pairs["closed_early"].astype(bool)
            & mean_p.between(P_MIN, P_MAX)
            & (pairs["n_trades_kalshi"] >= MIN_TRADES)
            & (pairs["n_trades_polymarket"] >= MIN_TRADES))
    return pairs[keep].reset_index(drop=True)


def add_disagreement(pairs: pd.DataFrame) -> pd.DataFrame:
    """Adds column ``d`` (disagreement in points) and ``agree_fees`` (d <= 2 points)."""
    out = pairs.copy()
    out["d"] = [disagreement([a, b]) for a, b in zip(out["price_kalshi"], out["price_polymarket"])]
    out["agree_fees"] = out["d"] <= AGREE_WITHIN
    return out


def to_rows(pairs: pd.DataFrame, grade: GradeXV1) -> pd.DataFrame:
    """Long format: one row per (pair, venue), each with that venue's own price.

    Both rows of a pair carry the pair's grade, disagreement and cluster. The
    output has the columns bars/phase0.py statistics expect: venue, price, y,
    brier, eb (excess Brier), cluster and the grade column ``grade_xv1``.
    """
    pairs = pairs.copy()
    pairs["grade_xv1"] = grade.grade(pairs["d"].values)
    parts = []
    for v in VENUES:
        r = pairs.drop(columns=[c for c in pairs.columns
                                if c.endswith("_kalshi") or c.endswith("_polymarket")]).copy()
        r["venue"] = v
        r["price"] = pairs[f"price_{v}"].values
        r["n_trades"] = pairs[f"n_trades_{v}"].values
        r["dollar_volume"] = pairs[f"dollar_volume_{v}"].values
        parts.append(r)
    rows = pd.concat(parts, ignore_index=True)
    if "y" in rows:
        rows["brier"] = (rows["price"] - rows["y"]) ** 2
        rows["eb"] = rows["brier"] - rows["price"] * (1 - rows["price"])
    return rows


def to_consensus_rows(pairs: pd.DataFrame, grade: GradeXV1) -> pd.DataFrame:
    """PRIMARY unit: one row per pair, priced at the equal-weight log-odds pool.

    The pool is the same function the live API uses for its consensus
    (bars/metrics/consensus.py). ``venue`` is set to "pair" so the Phase 0
    statistics treat the rows as one group (no venue weighting needed).
    """
    r = pairs.copy()
    r["grade_xv1"] = grade.grade(r["d"].values)
    r["venue"] = "pair"
    r["price"] = [logit_pool([a, b]) for a, b in zip(r["price_kalshi"], r["price_polymarket"])]
    # Sensitivity check: a plain average instead of the log-odds pool.
    r["price_mean"] = r[["price_kalshi", "price_polymarket"]].mean(axis=1)
    if "price_next_kalshi" in r:
        nxt = [logit_pool([a, b]) for a, b in zip(r["price_next_kalshi"], r["price_next_polymarket"])]
        r["move2"] = (np.asarray(nxt) - r["price"]) ** 2     # H6: squared 12 h move of the consensus
    if "y" in r:
        r["brier"] = (r["price"] - r["y"]) ** 2
        r["eb"] = r["brier"] - r["price"] * (1 - r["price"])
    return r


def mechanical_floor(rows: pd.DataFrame, col: str = "grade_xv1") -> float:
    """How much worse grade D's per-venue Brier must be than A's from arithmetic alone.

    For two prices a gap d apart, the average squared distance of the two
    from any truth exceeds the midpoint's by (d/2)^2. So the built-in part of
    the per-venue D - A gap is mean((d/2)^2 | D) - mean((d/2)^2 | A). It uses
    only d, never outcomes, so it can be computed before results exist.
    """
    pr = rows.drop_duplicates("pair_id")
    half_sq = (pr["d"] / 2) ** 2
    a, z = half_sq[pr[col] == "A"], half_sq[pr[col] == "D"]
    return float(z.mean() - a.mean()) if len(a) and len(z) else float("nan")


def more_liquid_gap(rows: pd.DataFrame) -> float:
    """H3: in each pair, Brier of the less-liquid venue minus the more-liquid one, averaged.

    Positive = when the two venues differ, the venue with more dollar volume
    in the look-back window tends to be the one that is right. Ties in
    volume are skipped.
    """
    gaps = []
    for _, g in rows.groupby("pair_id"):
        if len(g) != 2 or g["dollar_volume"].nunique() < 2:
            continue
        g = g.sort_values("dollar_volume")
        gaps.append(float(g["brier"].iloc[0] - g["brier"].iloc[1]))
    return float(np.mean(gaps)) if gaps else float("nan")


# ---------------------------------------------------------------------------
# 4. The pre-registered statistics (docs/PREREG_CROSSVENUE.md)
# ---------------------------------------------------------------------------
# Each takes CONSENSUS rows (to_consensus_rows) and returns one number; the
# runner wraps them in the day-clustered bootstrap. Positive always means
# "the grade works in the claimed direction".

def h1_primary(cons: pd.DataFrame) -> float:
    """PRIMARY. Price-matched Brier gap, grade D minus grade A, on the consensus."""
    return price_matched_gap(cons, "grade_xv1", value_col="brier")


def h6_move(cons: pd.DataFrame) -> float:
    """Price-matched gap D - A in the squared 12-hour move of the consensus.

    Not about the outcome, so not affected by single coin-flip results: asks
    whether the error bars should be wider when the venues disagree.
    """
    return price_matched_gap(cons.dropna(subset=["move2"]), "grade_xv1", value_col="move2")


def binned_residual(cons: pd.DataFrame, value: str = "brier", bins: int = 10) -> pd.Series:
    """``value`` minus the average ``value`` of rows in the same 10%-wide price bin."""
    b = np.clip((cons["price"] * bins).astype(int), 0, bins - 1)
    return cons[value] - cons.groupby(b)[value].transform("mean")


def h1s_spearman(cons: pd.DataFrame) -> float:
    """Rank correlation of disagreement with the price-adjusted Brier of the consensus.

    Uses every pair (not just grades A and D), so it is the most sensitive
    way to ask the H1 question; it is secondary because the product shows letters.
    """
    r = binned_residual(cons)
    return float(pd.Series(cons["d"].values).corr(pd.Series(r.values), method="spearman"))


def volume_grade(pairs: pd.DataFrame) -> np.ndarray:
    """Comparison grade for H2: quartiles of the pair's combined dollar volume.

    A = most volume. Like XV1, the cut-offs see only volume, never outcomes.
    """
    v = np.log1p(pairs["dollar_volume_kalshi"].values + pairs["dollar_volume_polymarket"].values)
    cuts = np.quantile(v, QUANTILES)
    idx = 3 - np.searchsorted(cuts, v, side="left")      # high volume -> A
    return np.array(GRADES, dtype=object)[np.clip(idx, 0, 3)]


def h2_beats_volume(cons: pd.DataFrame) -> float:
    """H1's gap minus the same gap for the volume-only grade (needs column grade_vol)."""
    return h1_primary(cons) - price_matched_gap(cons, "grade_vol", value_col="brier")
