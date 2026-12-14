"""Synthetic markets with a KNOWN true probability, for testing the pipeline.

Real data can never tell us the "true" probability of an event, so we test
the machinery on fake markets where we set it ourselves:

* every market has a true probability ``p_true`` and an outcome drawn from it;
* the displayed price wanders around ``p_true`` in log-odds, with noise that is
  **bigger when the market is thin** (``depth`` small): fewer traders, less
  information, larger price impact;
* trades arrive at a rate proportional to depth, with sizes that grow with depth.

If the grade works, grade-D (thin) markets must show higher excess Brier than
grade-A (deep) markets here. If even this test fails, the pipeline is broken,
whatever the real data says. Nothing in here is evidence about real markets.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..metrics.consensus import sigmoid
from ..metrics.liquidity import logit

T0 = 1_780_000_000          # an arbitrary start time (2026), unix seconds


def market(p_true: float, depth: float, rng: np.random.Generator, days: float = 8.0,
           noise_scale: float = 0.8, wallets: int | None = None) -> pd.DataFrame:
    """Trades for one synthetic market over ``days`` days.

    depth ~ 1 is thin (a handful of trades a day), depth ~ 100 is deep.
    Price error sd in log-odds = noise_scale / sqrt(depth).
    """
    n = max(2, rng.poisson(depth * 6 * days))
    ts = np.sort(T0 + rng.uniform(0, days * 86400, n))
    err_sd = noise_scale / np.sqrt(depth)
    # A slowly varying error: AR(1) in trade time, stationary sd = err_sd.
    phi = 0.97
    e = np.empty(n)
    e[0] = rng.normal(0, err_sd)
    for i in range(1, n):
        e[i] = phi * e[i - 1] + rng.normal(0, err_sd * np.sqrt(1 - phi ** 2))
    mid = sigmoid(logit(p_true) + e)
    side = rng.choice([-1, 1], n)
    half_spread = 0.04 / np.sqrt(depth)            # thin markets have wider spreads
    price = np.clip(np.round(mid + side * half_spread, 2), 0.01, 0.99)
    size = np.round(rng.lognormal(np.log(5 * np.sqrt(depth)), 1.0, n), 2)
    k = wallets or max(3, int(depth * 3))
    wallet = rng.integers(0, k, n).astype(str)
    df = pd.DataFrame({"ts": ts, "price": price, "size": size, "side": side,
                       "wallet": np.char.add("w", wallet)})
    df["usd"] = df["price"] * df["size"]
    return df


def panel(n_markets: int = 400, seed: int = 0, venue: str = "polymarket",
          noise_scale: float = 0.8) -> tuple[pd.DataFrame, dict]:
    """Many synthetic markets: returns (meta table, {ticker: trades}).

    Depth is log-uniform from 0.5 to 200; p_true uniform on [0.1, 0.9].
    Close time = T0 + 8 days; snapshot s = close - 24 h (as pre-registered).
    ``noise_scale`` sets how much noisier thin markets are (bigger = stronger effect).
    """
    rng = np.random.default_rng(seed)
    rows, tapes = [], {}
    for i in range(n_markets):
        depth = float(np.exp(rng.uniform(np.log(0.5), np.log(200))))
        p_true = float(rng.uniform(0.1, 0.9))
        tk = f"SYN-{i}"
        tapes[tk] = market(p_true, depth, rng, noise_scale=noise_scale)
        rows.append({"venue": venue, "ticker": tk, "event": f"E{i // 4}", "category": "synthetic",
                     "p_true": p_true, "depth": depth, "y": int(rng.random() < p_true),
                     "close_time": T0 + 8 * 86400, "s": T0 + 7 * 86400})
    return pd.DataFrame(rows), tapes


def phase0_dataset(n_markets: int = 2500, seed: int = 3, noise_scale: float = 1.6) -> pd.DataFrame:
    """A synthetic panel turned into exactly the table ``phase0.evaluate`` expects.

    Used by the pipeline test and the API test, so both train on the same thing.
    Close times are spread out so the time-ordered train/test split has work to do.
    """
    from ..features import price_at, snapshot_features   # local import: avoids a cycle
    from ..flags import flag_features
    meta, tapes = panel(n_markets, seed=seed, noise_scale=noise_scale)
    rng = np.random.default_rng(seed)
    rows = []
    for r in meta.to_dict("records"):
        t = tapes[r["ticker"]]
        f = {**snapshot_features(t, r["s"], r["venue"]), **flag_features(t, r["s"])}
        rows.append({"venue": r["venue"], "ticker": r["ticker"],
                     "category": rng.choice(["politics", "macro"]),
                     "cluster": r["event"], "close": r["close_time"] + rng.uniform(0, 1e6), "s": r["s"],
                     "y": r["y"], "price_next": price_at(t, r["close_time"]), "mid": np.nan, **f})
    return pd.DataFrame(rows)
