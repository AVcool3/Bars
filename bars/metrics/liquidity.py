"""Liquidity measures computed from trades alone.

Past order books are not available for most markets, so the grade has to be
built from the trade tape. Every function here takes a ``trades`` DataFrame
with (at least) these columns, the same schema for every venue:

    ts     unix seconds
    price  YES price in dollars, 0..1
    size   contracts / shares
    side   +1 taker bought YES, -1 taker sold YES

and returns a single number. Functions never look at the clock: the caller
(``bars.features.snapshot_features``) is responsible for passing only trades
from before the snapshot time.

References (see docs/ERROR_BARS_READING.md in Market-MakingTests-Hone):
Amihud (2002), Roll (1984).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 0.01  # prices are clipped to [EPS, 1-EPS] before taking logits


def logit(p):
    """log(p / (1-p)), with p clipped away from 0 and 1 so it stays finite."""
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def trade_usd(trades: pd.DataFrame) -> pd.Series:
    """Dollars the taker actually paid for each trade.

    Polymarket gives this directly (``usd``). On Kalshi a taker who buys YES
    pays ``price`` per contract and one who buys NO (side -1) pays
    ``1 - price``. Using YES-price x contracts for both (the first version)
    made a cheap-YES market look thin even when lots of money traded on NO,
    so the grade partly encoded the price itself (independent review, D6).
    """
    if "usd" in trades and trades["usd"].notna().all():
        return trades["usd"].astype(float)
    if "side" in trades:
        per = np.where(trades["side"].values > 0, trades["price"].values, 1.0 - trades["price"].values)
        return pd.Series(per * trades["size"].values, index=trades.index, dtype=float)
    return (trades["price"] * trades["size"]).astype(float)


def dollar_volume(trades: pd.DataFrame) -> float:
    """Total dollars traded (see ``trade_usd``)."""
    if trades.empty:
        return 0.0
    return float(trade_usd(trades).sum())


def hourly_bars(trades: pd.DataFrame) -> pd.DataFrame:
    """Last price and dollar volume per clock hour that had at least one trade."""
    if trades.empty:
        return pd.DataFrame(columns=["hour", "price", "usd"])
    t = trades.copy()
    t["hour"] = (t["ts"] // 3600).astype(np.int64)
    t["usd_"] = trade_usd(t)
    g = t.sort_values("ts").groupby("hour")
    return pd.DataFrame({"hour": g.size().index, "price": g["price"].last().values,
                         "usd": g["usd_"].sum().values})


def amihud(trades: pd.DataFrame) -> float:
    """Amihud illiquidity: average |change in logit price| per dollar traded,
    over consecutive trading hours. Higher = a dollar moves the price more.

    Uses logit changes rather than raw changes so a move from 0.02 to 0.04
    counts as large (it doubled the odds) and 0.50 to 0.52 as small.
    NaN if fewer than two trading hours.
    """
    b = hourly_bars(trades)
    if len(b) < 2:
        return float("nan")
    moves = np.abs(np.diff(logit(b["price"].values)))
    usd = b["usd"].values[1:]
    ok = usd > 0
    if not ok.any():
        return float("nan")
    return float(np.mean(moves[ok] / usd[ok]))


def roll_spread(trades: pd.DataFrame) -> float:
    """Roll (1984) implied spread from trade-to-trade price changes.

    When trades bounce between bid and ask, consecutive price changes are
    negatively correlated: cov(Δp_t, Δp_{t-1}) = -s²/4, so s = 2·sqrt(-cov).
    If the covariance is positive (trending prices) the estimate is set to 0,
    the usual convention. NaN with fewer than 3 price changes.
    """
    p = trades.sort_values("ts")["price"].values.astype(float)
    if len(p) < 4:
        return float("nan")
    d = np.diff(p)
    c = np.cov(d[1:], d[:-1])[0, 1]
    return float(2 * np.sqrt(-c)) if c < 0 else 0.0


def staleness_hours(trades: pd.DataFrame, at: float) -> float:
    """Hours between the last trade before ``at`` and ``at`` (inf if none)."""
    before = trades[trades["ts"] < at]
    if before.empty:
        return float("inf")
    return float((at - before["ts"].max()) / 3600)


def hourly_volatility(trades: pd.DataFrame) -> float:
    """Standard deviation of hourly logit price changes (NaN if < 3 hours)."""
    b = hourly_bars(trades)
    if len(b) < 3:
        return float("nan")
    return float(np.std(np.diff(logit(b["price"].values)), ddof=1))


def thin_hours_share(trades: pd.DataFrame, start_h: int = 0, end_h: int = 12) -> float:
    """Share of dollar volume traded between ``start_h`` and ``end_h`` UTC
    (US overnight / Asia hours, where suspicious activity clusters)."""
    if trades.empty:
        return float("nan")
    usd = trades["usd"] if "usd" in trades else trades["price"] * trades["size"]
    hour = (trades["ts"] // 3600 % 24).astype(int)
    tot = usd.sum()
    return float(usd[(hour >= start_h) & (hour < end_h)].sum() / tot) if tot > 0 else float("nan")


def weekend_share(trades: pd.DataFrame) -> float:
    """Share of dollar volume traded on Saturday or Sunday (UTC)."""
    if trades.empty:
        return float("nan")
    usd = trades["usd"] if "usd" in trades else trades["price"] * trades["size"]
    # 1970-01-01 was a Thursday, so (days + 3) % 7 gives Monday=0 ... Sunday=6.
    dow = ((trades["ts"] // 86400 + 3) % 7).astype(int)
    tot = usd.sum()
    return float(usd[dow >= 5].sum() / tot) if tot > 0 else float("nan")


def size_herfindahl(trades: pd.DataFrame) -> float:
    """Herfindahl index of trade sizes: sum of squared shares of volume.
    1 = one trade is all the volume; 1/n = n equal trades. Used for Kalshi,
    where wallets are not visible, as a stand-in for concentration."""
    if trades.empty:
        return float("nan")
    s = trades["size"].values.astype(float)
    tot = s.sum()
    return float(np.sum((s / tot) ** 2)) if tot > 0 else float("nan")
