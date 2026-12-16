"""Two summaries learned from past markets: a historical frequency and a 24 h range.

1. ``CalibrationBands`` -> **historical_frequency** in the live response.
   Among past markets at about the same price, how often did the event
   actually happen? The band is a Wilson interval around that observed
   frequency. Read it as: "past markets priced 60-70% resolved YES between
   48% and 66% of the time". It describes the GROUP of past markets, not
   this market, and it is NOT an error bar around the price: it used to be
   shown as "price ± x", and an outside review found 89 of 364 price/grade
   combinations where the price sat outside its own interval, because the
   group's observed frequency differs from the price (miscalibration), not
   because the price is uncertain.
   The live API looks it up by price only (``by_price``); the per-grade cells
   are kept for the frozen Phase 0 backtest.

2. ``MondrianConformal`` -> **move_interval_24h**. Where will the price be in
   24 hours? Split conformal prediction, done separately per grade
   ("Mondrian"): if markets are exchangeable within a grade, at least 90% of
   new markets fall inside their interval (Angelopoulos & Bates, 2021).

   Why the shipped model gives 0-100% for an A-grade 60% market (investigated
   Dec 2026): the quantile code is correct (rank ceil((n+1)(1-alpha)) of the
   sorted residuals; every grade cell has ~285 markets, so cells are not
   tiny). The problem is the TRAINING TARGET built in bars/phase0.py: the
   snapshot is taken 24 h before the scheduled close and ``price_next`` is the
   last trade before trading stopped, i.e. usually the price as the market
   was settling. So the "24 h move" it learned is mostly the jump from the
   price to the outcome (0 or 1): 60% of A-grade training markets ended below
   3% or above 97%. Active (A) markets trade right up to settlement, so they
   show the BIGGEST jumps (90th-percentile residual 0.65 vs 0.47 for D),
   which makes center ± 0.65 cover all of [0, 1]. The interval answers
   "where will the last trade before settlement be, for a market closing in
   about a day", not "where will the price be tomorrow" for a market that
   does not close tomorrow. Fixing that
   needs a retrained model with a true 24 h-ahead target (phase0, frozen
   here); until then the live API refuses to show degenerate ranges
   (``usable_interval``). One real robustness bug was fixed: ``fit`` now
   drops NaN/inf residuals, which used to count toward n and could be picked
   as the quantile.
"""

from __future__ import annotations

import json
import math

import numpy as np

from .calibration import wilson_interval


class MondrianConformal:
    """Per-group split-conformal intervals of the form center ± q_group."""

    def __init__(self, alpha: float = 0.10):
        self.alpha = alpha
        self.q: dict[str, float] = {}
        self.n: dict[str, int] = {}

    def fit(self, residuals, groups) -> "MondrianConformal":
        """residuals = |realized - center| on held-out calibration markets."""
        r = np.abs(np.asarray(residuals, float))
        g = np.asarray(groups)
        # Drop residuals that are not finite (e.g. no price a day later). They
        # used to stay in: np.sort puts NaN last, so they inflated n and the
        # chosen rank could land on a NaN, giving a NaN interval. The Phase 0
        # pipeline already drops them before calling fit, so its numbers are
        # unchanged by this.
        ok = np.isfinite(r)
        r, g = r[ok], g[ok]
        for k in np.unique(g):
            rk = np.sort(r[g == k])
            n = len(rk)
            # The finite-sample-valid quantile: the ceil((n+1)(1-alpha))-th
            # smallest residual. If n is too small for that rank, use +inf
            # (an honest "we can't promise anything" interval).
            rank = math.ceil((n + 1) * (1 - self.alpha))
            self.q[str(k)] = float(rk[rank - 1]) if rank <= n else float("inf")
            self.n[str(k)] = int(n)
        return self

    def interval(self, center: float, group) -> tuple[float, float]:
        """center ± q for the group, clipped to [0, 1].

        Clipping makes the range asymmetric near 0 or 1 (e.g. 0.95 ± 0.1 ->
        [0.85, 1.0]). An unknown group gets q = inf, i.e. [0, 1].
        Used by the backtest; the live API calls ``usable_interval``.
        """
        q = self.q.get(str(group), float("inf"))
        return (max(0.0, center - q), min(1.0, center + q))

    def usable_interval(self, center: float, group, min_n: int = 50,
                        max_width: float = 0.9) -> tuple[float, float] | None:
        """``interval`` if it says something, else None.

        None when
        * the group has fewer than ``min_n`` calibration markets (or is unknown,
          e.g. the market has no grade): with n = 50 the 90% quantile is the
          46th of 50 residuals, already a noisy estimate; below that we would
          be showing noise. Change ``min_n`` here or at the call site.
        * q is not finite (too few markets for the finite-sample rank), or
        * the clipped range is at least ``max_width`` wide (0.9 = 90 points):
          "somewhere between 5% and 100%" tells a reader nothing and, with the
          current model, mostly reflects the settlement-jump target described
          in the module docstring.
        """
        key = str(group)
        if group is None or self.n.get(key, 0) < min_n:
            return None
        q = self.q.get(key, float("inf"))
        if not np.isfinite(q):
            return None
        lo, hi = self.interval(center, group)
        if hi - lo >= max_width:
            return None
        return (lo, hi)

    def to_dict(self) -> dict:
        return {"alpha": self.alpha, "q": self.q, "n": self.n}

    @classmethod
    def from_dict(cls, d: dict) -> "MondrianConformal":
        m = cls(d["alpha"])
        m.q, m.n = dict(d["q"]), dict(d["n"])
        return m


class CalibrationBands:
    """Observed-frequency bands by (grade, price bin), with fallbacks.

    ``fit`` fills two kinds of cells: ``"<grade>|<bin>"`` (one grade) and
    ``"*|<bin>"`` (all grades pooled, i.e. keyed by price only). Bins are
    tenths of probability: bin 6 = prices in [0.6, 0.7).

    ``interval(p, grade)``: the grade cell, or the pooled cell if the grade
    cell has fewer than ``min_n`` training markets (``pooled`` says which).
    Used by the frozen Phase 0 backtest.

    ``by_price(p)``: always the pooled, price-only cell. Used by the live API,
    because the grade was shown not to predict accuracy, so splitting past
    markets by grade only makes each group smaller and noisier.
    """

    def __init__(self, bins: int = 10, conf: float = 0.9, min_n: int = 20):
        self.bins, self.conf, self.min_n = bins, conf, min_n
        self.cells: dict[str, list[float]] = {}   # key -> [k_yes, n]

    def _bin(self, p: float) -> int:
        return int(min(self.bins - 1, max(0, math.floor(p * self.bins))))

    def fit(self, p, y, grades) -> "CalibrationBands":
        for pi, yi, gi in zip(np.asarray(p, float), np.asarray(y, float), np.asarray(grades)):
            b = self._bin(pi)
            for key in (f"{gi}|{b}", f"*|{b}"):
                c = self.cells.setdefault(key, [0.0, 0.0])
                c[0] += yi
                c[1] += 1
        return self

    def interval(self, p: float, grade) -> dict:
        b = self._bin(p)
        k, n = self.cells.get(f"{grade}|{b}", [0.0, 0.0])
        pooled = n < self.min_n
        if pooled:
            k, n = self.cells.get(f"*|{b}", [0.0, 0.0])
        lo, hi = wilson_interval(k, n, self.conf)
        return {"interval": [lo, hi], "observed": (k / n) if n else None, "n": int(n), "pooled": pooled}

    def by_price(self, p: float) -> dict | None:
        """The all-grades band for p's price bin, or None if no past market fell in it.

        Same keys as ``interval``; ``pooled`` is always True (all grades).
        ``p`` NaN/inf -> None.
        """
        if p is None or not np.isfinite(p):
            return None
        k, n = self.cells.get(f"*|{self._bin(p)}", [0.0, 0.0])
        if n <= 0:
            return None
        lo, hi = wilson_interval(k, n, self.conf)
        return {"interval": [lo, hi], "observed": k / n, "n": int(n), "pooled": True}

    def to_dict(self) -> dict:
        return {"bins": self.bins, "conf": self.conf, "min_n": self.min_n, "cells": self.cells}

    @classmethod
    def from_dict(cls, d: dict) -> "CalibrationBands":
        c = cls(d["bins"], d["conf"], d["min_n"])
        c.cells = {k: list(v) for k, v in d["cells"].items()}
        return c


def dumps(obj) -> str:
    return json.dumps(obj.to_dict())
