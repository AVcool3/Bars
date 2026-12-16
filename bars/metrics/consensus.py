"""Combining several sources into one number, and measuring disagreement.

Each source (a venue, options-implied probability, a forecasting platform)
gives a probability. The consensus is an average **in log-odds**, which treats
0.02 → 0.04 as a big move and keeps the result inside (0, 1). Satopää et al.
(2014) show that pushing the average slightly further from 50%
("extremizing", a > 1) often helps when sources hold different information;
it defaults to 1 (no extremizing) until tested.

The live API (bars/live.py) gives every usable source the SAME weight. It
used to weight sources by their liquidity grade, but three pre-registered
tests showed that grade does not predict which prices are wrong, and the
weighting made the consensus depend on which venue you happened to query
(the queried venue had a grade, matched venues did not). ``logit_pool``
still accepts weights because the frozen cross-venue study
(bars/grade_xv.py) calls it; do not change its behaviour.

Disagreement is the **range** of the sources' prices (max - min), in
probability units, with a low / medium / high label. A range is what a
reader sees ("Kalshi says 60%, Polymarket 67%": a 7-point gap); the old
weighted standard deviation shrank that same gap to about 3 points.
"""

from __future__ import annotations

import numpy as np

from .liquidity import logit

# Disagreement labels, in probability units (0.02 = 2 points).
# LOW: two prices within ~2 points cannot be traded against each other at a
#      profit after Kalshi's ~2 cent fee, so a gap that small is "within fees"
#      (same threshold as AGREE_WITHIN in bars/grade_xv.py).
# MEDIUM: up to 5 points. Anything wider is "high".
# Change these two numbers to move the labels; tests/test_consensus.py pins them.
LOW, MEDIUM = 0.02, 0.05

# Name of the measure, returned with the number so a client never has to guess
# whether "0.07" is a range, a standard deviation or something else.
MEASURE = "range"


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, float)))


def logit_pool(prices, weights=None, extremize: float = 1.0) -> float:
    """Weighted log-odds average of probabilities (equal weights if ``weights`` is None).

    Kept exactly as it was: bars/grade_xv.py (frozen) depends on it.
    """
    p = np.asarray(prices, float)
    w = np.ones_like(p) if weights is None else np.asarray(weights, float)
    if len(p) == 0 or w.sum() <= 0:
        return float("nan")
    return float(sigmoid(extremize * np.sum(w * logit(p)) / w.sum()))


def disagreement(prices) -> dict:
    """Range of the sources' prices (max - min) plus a low / medium / high label.

    Returns ``{"value": float | None, "level": str | None, "measure": "range"}``.
    With fewer than two finite prices there is nothing to compare, so value and
    level are None (JSON null), not 0: "no second source" is not "agreement".

    The range is order-independent and unweighted: it is the plain gap a reader
    would compute from the listed prices.
    """
    p = np.asarray(prices, float)
    p = p[np.isfinite(p)]
    if len(p) < 2:
        return {"value": None, "level": None, "measure": MEASURE}
    value = float(p.max() - p.min())
    # Round before comparing: 0.62 - 0.60 is stored as 0.020000000000000018,
    # which would otherwise land just above the 0.02 "low" cut-off.
    v = round(value, 6)
    level = "low" if v <= LOW else "medium" if v <= MEDIUM else "high"
    return {"value": value, "level": level, "measure": MEASURE}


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
