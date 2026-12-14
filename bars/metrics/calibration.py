"""Scoring forecasts: Brier, excess Brier, calibration, and bootstrap CIs.

The key idea for Error Bars is **excess Brier**:

    EB = (p - y)² - p(1 - p)

If a price p is perfectly calibrated (the event happens with probability p),
the expected squared error is exactly p(1-p). So EB has expectation 0 at
every price, and a positive average means "worse than a calibrated price".
That removes the trap that markets near 50% always have bigger squared
errors than markets near 5% or 95%, even when both are perfectly honest.

References: Brier (1950); Murphy (1973) decomposition; bootstrap CIs
resample whole clusters (events) because markets in one event move together.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import optimize, stats

from .liquidity import logit


def brier(p, y) -> np.ndarray:
    """Squared error per market."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    return (p - y) ** 2


def excess_brier(p, y) -> np.ndarray:
    """(p - y)² - p(1-p): expectation 0 for a calibrated price."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    return (p - y) ** 2 - p * (1 - p)


def murphy_decomposition(p, y, bins: int = 10) -> dict:
    """Brier = reliability - resolution + uncertainty (Murphy 1973).

    reliability: how far each bin's average forecast is from what happened
    (0 = perfectly calibrated); resolution: how much bins differ from the base
    rate (higher = more informative); uncertainty: base rate × (1 - base rate).
    The identity is exact when forecasts are constant within each bin.
    """
    p, y = np.asarray(p, float), np.asarray(y, float)
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    base = y.mean()
    rel = res = 0.0
    n = len(p)
    for b in range(bins):
        m = idx == b
        if not m.any():
            continue
        w = m.sum() / n
        rel += w * (p[m].mean() - y[m].mean()) ** 2
        res += w * (y[m].mean() - base) ** 2
    return {"brier": float(np.mean((p - y) ** 2)), "reliability": float(rel),
            "resolution": float(res), "uncertainty": float(base * (1 - base))}


def calibration_slope(p, y) -> tuple[float, float]:
    """Fit P(y=1) = sigmoid(a + b·logit(p)) by maximum likelihood.

    Returns (intercept a, slope b). A calibrated price gives a≈0, b≈1;
    b < 1 means prices are too extreme (overconfident), b > 1 too timid.
    """
    x = logit(p)
    y = np.asarray(y, float)

    def nll(theta):
        z = theta[0] + theta[1] * x
        return np.sum(np.logaddexp(0, z) - y * z)

    r = optimize.minimize(nll, x0=[0.0, 1.0], method="BFGS")
    return float(r.x[0]), float(r.x[1])


def wilson_interval(k: float, n: float, conf: float = 0.9) -> tuple[float, float]:
    """Wilson score interval for a proportion k/n (well-behaved at 0 and n)."""
    if n <= 0:
        return (0.0, 1.0)
    z = stats.norm.ppf(0.5 + conf / 2)
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * np.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return (float(max(0.0, c - h)), float(min(1.0, c + h)))


def reliability_bins(p, y, bins: int = 10, conf: float = 0.9) -> list[dict]:
    """Reliability-diagram points: mean forecast vs observed frequency per bin."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        if m.sum() == 0:
            continue
        lo, hi = wilson_interval(y[m].sum(), m.sum(), conf)
        out.append({"p_mean": float(p[m].mean()), "y_mean": float(y[m].mean()), "n": int(m.sum()),
                    "ci": [lo, hi]})
    return out


def cluster_bootstrap(df: pd.DataFrame, cluster: str, statistic, n_boot: int = 5000,
                      seed: int = 0, conf: float = 0.95) -> dict:
    """Percentile bootstrap CI that resamples whole clusters (e.g. events).

    ``statistic(df) -> float``. Clusters are drawn with replacement; every
    market of a drawn cluster comes along. Returns estimate, ci, and the
    bootstrap draws (for permutation-style plots). Draws that produce NaN
    (e.g. a grade with no markets in that resample) are dropped and counted.
    """
    rng = np.random.default_rng(seed)
    df = df.reset_index(drop=True)
    # Row positions of each cluster, so a resample is one fast .take().
    pos = [np.asarray(ix) for ix in df.groupby(cluster, sort=False).indices.values()]
    est = float(statistic(df))
    draws = []
    nan = 0
    k = len(pos)
    for _ in range(n_boot):
        pick = rng.integers(0, k, k)
        v = statistic(df.take(np.concatenate([pos[i] for i in pick])))
        if np.isfinite(v):
            draws.append(v)
        else:
            nan += 1
    draws = np.array(draws)
    a = (1 - conf) / 2
    ci = [float(np.quantile(draws, a)), float(np.quantile(draws, 1 - a))] if len(draws) else [np.nan, np.nan]
    return {"estimate": est, "ci": ci, "n_boot": int(len(draws)), "n_nan": nan, "draws": draws}


def expected_excess_brier(p: float, q: float) -> float:
    """E[excess Brier] when the price is p but the event's true probability is q.

    Works out to (p - q)(2p - 1). So excess Brier is positive when a price is
    too EXTREME (further from 50% than the truth) and negative when it is too
    TIMID. For a price that is the truth plus zero-mean noise e (in
    probability), the expectation is about 2·Var(e) > 0: noisy prices score
    worse on average, which is what Phase 0 needs, but a market that is
    systematically too timid would look *better* than calibrated. That is why
    Phase 0 also reports the price-matched Brier gap and calibration slopes.
    """
    return (p - q) * (2 * p - 1)


def price_matched_gap(df: pd.DataFrame, group_col: str, worse: str = "D", better: str = "A",
                      value_col: str = "brier", bins: int = 10, min_n: int = 3) -> float:
    """Average difference in ``value_col`` between two groups at the SAME displayed price.

    Markets are put into price bins (0-10%, 10-20%, ...). Inside each bin we take
    mean(value | worse) - mean(value | better), then average over bins weighted
    by how many markets the bin holds. This answers the practical question
    "two markets both show 62%: how much more wrong is the grade-D one?",
    and does not depend on the two groups having similar price mixes.
    Bins where either group has fewer than ``min_n`` markets are skipped.
    """
    b = np.clip((df["price"] * bins).astype(int), 0, bins - 1)
    gaps, w = [], []
    for _, s in df.groupby(b):
        x = s.loc[s[group_col] == worse, value_col]
        z = s.loc[s[group_col] == better, value_col]
        if len(x) >= min_n and len(z) >= min_n:
            gaps.append(x.mean() - z.mean())
            w.append(len(x) + len(z))
    return float(np.average(gaps, weights=w)) if gaps else float("nan")
