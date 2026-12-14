"""Manipulation warning flags, added after the attack lab (not part of GradeV0).

The attack lab (reports/ATTACKS.md) found that the v0 grade *rewards* activity,
so wash trading and split pumps can raise a grade instead of lowering it.
Changing the grade itself would break the pre-registered Phase 0 test, so these
signals are shown as **warnings** next to the grade instead. Whether they
should become grade inputs is an exploratory analysis in Phase 0 and a
pre-registered question for the next round.

Signals (all use only trades before the snapshot ``s``):
* ``final_hour_share``: share of the 7-day dollar volume traded in the final hour
  ("marking the close"). Best single signal against every pump in the sim.
* ``last_vs_vwap``: |last price - 24 h dollar-weighted average price|. A pump or
  a tiny stale print leaves the last trade far from where money actually traded.
* ``new_wallet_share``: share of the last 24 h volume from wallets first seen in
  that day (Polymarket only: Kalshi does not publish wallets).

Thresholds are the 95th percentile of each signal among *real* training
markets on the same venue, so each flag fires on about 5% of normal markets.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SIGNALS = ["final_hour_share", "last_vs_vwap", "new_wallet_share"]
MESSAGES = {
    "final_hour_share": "{v:.0%} of the week's volume traded in the last hour (possible push before display)",
    "last_vs_vwap": "last trade is {v:.0%} away from the 24 h average traded price",
    "new_wallet_share": "{v:.0%} of the last day's volume came from wallets new that day",
}


def flag_features(trades: pd.DataFrame, s: float) -> dict:
    """The three signals at snapshot time ``s``. NaN when not computable."""
    out = {k: np.nan for k in SIGNALS}
    past = trades[(trades["ts"] < s) & (trades["ts"] >= s - 7 * 86400)].sort_values("ts")
    if past.empty:
        return out
    usd = past["usd"] if "usd" in past else past["price"] * past["size"]
    past = past.assign(usd=usd.astype(float))
    day, hour = past[past["ts"] >= s - 86400], past[past["ts"] >= s - 3600]
    tot = past["usd"].sum()
    if tot > 0:
        out["final_hour_share"] = float(hour["usd"].sum() / tot)
    if day["usd"].sum() > 0:
        vwap = (day["price"] * day["usd"]).sum() / day["usd"].sum()
        out["last_vs_vwap"] = float(abs(past["price"].iloc[-1] - vwap))
        if "wallet" in past and past["wallet"].notna().any():
            first_seen = past.groupby("wallet")["ts"].min()
            fresh = first_seen[first_seen >= s - 86400].index
            out["new_wallet_share"] = float(day.loc[day["wallet"].isin(fresh), "usd"].sum() / day["usd"].sum())
    return out


def fit_thresholds(df: pd.DataFrame, q: float = 0.95, min_n: int = 30) -> dict:
    """{venue: {signal: threshold}} from a table with columns venue + SIGNALS."""
    out = {}
    for v, g in df.groupby("venue"):
        out[v] = {}
        for k in SIGNALS:
            x = g[k].replace([np.inf, -np.inf], np.nan).dropna() if k in g else pd.Series(dtype=float)
            if len(x) >= min_n:
                out[v][k] = float(x.quantile(q))
    return out


def warnings_for(feat: dict, thresholds: dict | None, venue: str) -> list[str]:
    """Plain-language warnings for every signal above its venue threshold."""
    th = (thresholds or {}).get(venue, {})
    out = []
    for k, t in th.items():
        v = feat.get(k)
        if v is not None and np.isfinite(v) and v > t:
            out.append(MESSAGES[k].format(v=v))
    return out


def any_flag(df: pd.DataFrame, thresholds: dict) -> np.ndarray:
    """Boolean per row: does any signal exceed its venue threshold?"""
    hit = np.zeros(len(df), dtype=bool)
    for v, th in thresholds.items():
        m = (df["venue"] == v).values
        for k, t in th.items():
            if k in df:
                hit[m] |= (df.loc[m, k].fillna(-np.inf).values > t)
    return hit
