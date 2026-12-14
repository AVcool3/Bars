"""Combining several sources into one number, and measuring disagreement.

Each source (a venue, options-implied probability, a forecasting platform)
gives a probability and a weight. The consensus is a weighted average **in
log-odds**, which treats 0.02 → 0.04 as a big move and keeps the result
inside (0, 1). Satopää et al. (2014) show that pushing the average slightly
further from 50% ("extremizing", a > 1) often helps when sources hold
different information; it defaults to 1 (no extremizing) until tested.

Disagreement is the weighted standard deviation of the sources' probabilities.
"""

from __future__ import annotations

import numpy as np

from .liquidity import logit

# Disagreement levels, in probability points (0.05 = 5 points).
LOW, HIGH = 0.04, 0.10


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, float)))


def logit_pool(prices, weights=None, extremize: float = 1.0) -> float:
    """Weighted log-odds average of probabilities."""
    p = np.asarray(prices, float)
    w = np.ones_like(p) if weights is None else np.asarray(weights, float)
    if len(p) == 0 or w.sum() <= 0:
        return float("nan")
    return float(sigmoid(extremize * np.sum(w * logit(p)) / w.sum()))


def disagreement(prices, weights=None) -> dict:
    """Weighted standard deviation of the sources, plus a low/medium/high label."""
    p = np.asarray(prices, float)
    if len(p) < 2:
        return {"value": 0.0, "level": "n/a"}
    w = np.ones_like(p) if weights is None else np.asarray(weights, float)
    m = np.sum(w * p) / w.sum()
    sd = float(np.sqrt(np.sum(w * (p - m) ** 2) / w.sum()))
    level = "low" if sd < LOW else "medium" if sd < HIGH else "high"
    return {"value": sd, "level": level}


def pooled_interval(intervals, weights=None) -> list[float]:
    """Combine sources' intervals by pooling their endpoints in log-odds.

    This is a display summary, not a probability statement: it shows where
    the weighted sources jointly put the lower and upper ends.
    """
    iv = [(lo, hi) for lo, hi in intervals if lo is not None and hi is not None]
    if not iv:
        return [float("nan"), float("nan")]
    w = None if weights is None else [wt for wt, i in zip(weights, intervals) if i[0] is not None]
    return [logit_pool([a for a, _ in iv], w), logit_pool([b for _, b in iv], w)]
