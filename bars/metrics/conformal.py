"""The two error bars, both learned from past markets.

1. ``CalibrationBands``: **interval_90**. Among past markets with a similar
   price and the same grade, how often did the event actually happen? The
   band is a Wilson interval around that observed frequency. Read it as:
   "markets like this one, priced 55-65% and graded C, came true between 48%
   and 66% of the time".

2. ``MondrianConformal``: **move_interval_24h**. Where will the price be in
   24 hours? Split conformal prediction, done separately per grade
   ("Mondrian"), so each grade gets its own width and its own coverage
   guarantee: if markets are exchangeable within a grade, at least 90% of
   new markets fall inside their interval (Angelopoulos & Bates, 2021).
   Wider intervals for grade D than grade A is the visible payoff.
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
        q = self.q.get(str(group), float("inf"))
        return (max(0.0, center - q), min(1.0, center + q))

    def to_dict(self) -> dict:
        return {"alpha": self.alpha, "q": self.q, "n": self.n}

    @classmethod
    def from_dict(cls, d: dict) -> "MondrianConformal":
        m = cls(d["alpha"])
        m.q, m.n = dict(d["q"]), dict(d["n"])
        return m


class CalibrationBands:
    """Observed-frequency bands by (grade, price bin), with fallbacks.

    If a (grade, bin) cell has fewer than ``min_n`` training markets, the band
    uses all grades in that price bin instead, and says so (``pooled``).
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

    def to_dict(self) -> dict:
        return {"bins": self.bins, "conf": self.conf, "min_n": self.min_n, "cells": self.cells}

    @classmethod
    def from_dict(cls, d: dict) -> "CalibrationBands":
        c = cls(d["bins"], d["conf"], d["min_n"])
        c.cells = {k: list(v) for k, v in d["cells"].items()}
        return c


def dumps(obj) -> str:
    return json.dumps(obj.to_dict())
