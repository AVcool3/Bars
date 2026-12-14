"""Snapshot features: everything the grade is allowed to know at time ``s``.

This is the **only** place features are computed, for the backtest, the API
and the simulator alike. The no-look-ahead rule is enforced here: trades and
candles at or after ``s`` are dropped before anything is measured, and
``tests/test_features.py`` checks it by adding fake future trades and
confirming no feature changes ("time-travel test").

Feature names match docs/PREREGISTRATION.md.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .metrics import liquidity as L
from .metrics import wallets as W

LOOKBACK_DAYS = 7.0

# Columns produced by snapshot_features, in a fixed order (used by the API and tests).
FEATURES = [
    "price", "n_trades", "dollar_volume", "log_dollar_volume", "log_trades", "hours_since_last_trade",
    "log_staleness", "amihud", "log_amihud", "roll_spread", "quoted_spread", "volatility",
    "thin_hours_share", "weekend_share", "concentration", "top5_wallet_share", "washlike_share",
    "unique_wallets", "dist_from_half",
]


def price_at(trades: pd.DataFrame, t: float) -> float:
    """Last trade price strictly before time t (NaN if none)."""
    before = trades[trades["ts"] < t]
    return float(before.sort_values("ts")["price"].iloc[-1]) if len(before) else float("nan")


def quoted_spread_at(candles: pd.DataFrame | None, t: float) -> float:
    """Ask - bid from the last hourly candle that ENDED at or before t.

    A candle stamped ``ts`` covers the hour ending at ``ts``, so only candles
    with ts <= t are known at time t. NaN if unavailable or one-sided.
    """
    if candles is None or candles.empty:
        return float("nan")
    c = candles[candles["ts"] <= t].dropna(subset=["bid", "ask"])
    if c.empty:
        return float("nan")
    last = c.sort_values("ts").iloc[-1]
    # bid 0 or ask 1 means one side of the book was empty: no real spread.
    if not (0 < last["bid"] and last["ask"] < 1):
        return float("nan")
    s = float(last["ask"] - last["bid"])
    return s if 0 <= s <= 1 else float("nan")


def snapshot_features(trades: pd.DataFrame, s: float, venue: str, candles: pd.DataFrame | None = None,
                      lookback_days: float = LOOKBACK_DAYS) -> dict:
    """All grade inputs for one market at snapshot time ``s`` (unix seconds).

    ``trades`` may contain trades after ``s``; they are ignored.
    """
    past = trades[(trades["ts"] < s) & (trades["ts"] >= s - lookback_days * 86400)]
    candles_past = None if candles is None else candles[candles["ts"] <= s]
    p = price_at(trades, s)
    n = len(past)
    dv = L.dollar_volume(past)
    stale = L.staleness_hours(trades, s)
    am = L.amihud(past)
    top5 = W.top_k_share(past, 5) if venue == "polymarket" else float("nan")
    # Concentration: wallet-based where wallets exist, trade-size based otherwise.
    conc = top5 if venue == "polymarket" else L.size_herfindahl(past)
    return {
        "price": p,
        "n_trades": float(n),
        "dollar_volume": dv,
        "log_dollar_volume": float(np.log1p(dv)),
        "log_trades": float(np.log1p(n)),
        "hours_since_last_trade": stale,
        "log_staleness": float(np.log1p(min(stale, 24 * 365))),
        "amihud": am,
        "log_amihud": float(np.log(am)) if am and am > 0 else float("nan"),
        "roll_spread": L.roll_spread(past),
        "quoted_spread": quoted_spread_at(candles_past, s) if venue == "kalshi" else float("nan"),
        "volatility": L.hourly_volatility(past),
        "thin_hours_share": L.thin_hours_share(past),
        "weekend_share": L.weekend_share(past),
        "concentration": conc,
        "top5_wallet_share": top5,
        "washlike_share": W.washlike_share(past) if venue == "polymarket" else float("nan"),
        "unique_wallets": W.unique_wallets(past) if venue == "polymarket" else float("nan"),
        "dist_from_half": abs(p - 0.5) if np.isfinite(p) else float("nan"),
    }
