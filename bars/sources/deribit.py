"""Options-implied probability that a crypto price ends above a strike (Deribit).

What this gives you
-------------------
A third, *independent* bar next to prediction-market prices: what the BTC/ETH
options market implies about P(price at time T > K). It comes from a
different set of traders with different incentives, so agreement with it is
stronger evidence than agreement between two prediction markets that
arbitrageurs keep in line.

How it is computed (all public data, no key needed)
---------------------------------------------------
1. Download every listed option's mark implied volatility (``mark_iv``) and
   the forward price of its expiry (``underlying_price``).
2. For each expiry, build a smile: IV as a function of strike (calls and
   puts at the same strike are averaged; Deribit marks them almost equal).
3. Interpolate to the target time T *in total variance* (w = IV^2 * years),
   which is the standard no-arbitrage way to interpolate between expiries.
4. Probability of finishing above K (Breeden & Litzenberger 1978):

       P(S_T > K) = N(d2) - F * phi(d1) * sqrt(tau) * dIV/dK

   The first term is the textbook Black-Scholes answer. The second term is
   the *skew correction*: when IV rises for low strikes (usual for BTC), the
   market puts more weight on crashes than a flat-vol model would.

Caveat shown to users: this is a **risk-neutral** probability. It includes a
risk premium (people pay extra for crash protection), so it is not the same
as a real-world forecast. The API labels it ``kind = "options-implied"``.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..data.polymarket import get_json   # small JSON GET with retries/backoff

API = "https://www.deribit.com/api/v2/public"
YEAR = 365.25 * 86400
EXPIRY_HOUR_UTC = 8          # Deribit options expire at 08:00 UTC
MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def parse_instrument(name: str) -> dict | None:
    """'BTC-18DEC26-50000-C' -> {asset, expiry_ts, strike, type}."""
    try:
        asset, exp, strike, kind = name.split("-")
        day, mon, yr = int(exp[:-5]), MONTHS[exp[-5:-2]], 2000 + int(exp[-2:])
        ts = pd.Timestamp(year=yr, month=mon, day=day, hour=EXPIRY_HOUR_UTC, tz="UTC").timestamp()
        return {"asset": asset, "expiry_ts": float(ts), "strike": float(strike), "type": kind}
    except (ValueError, KeyError):
        return None


def chain_from_summaries(rows: list[dict]) -> pd.DataFrame:
    """Turn Deribit book summaries into a tidy option chain.

    Columns: asset, expiry_ts, strike, iv (decimal, e.g. 0.57), forward, oi.
    """
    out = []
    for r in rows:
        meta = parse_instrument(r.get("instrument_name", ""))
        iv = r.get("mark_iv")
        if not meta or iv is None or not r.get("underlying_price"):
            continue
        out.append({**meta, "iv": float(iv) / 100.0, "forward": float(r["underlying_price"]),
                    "oi": float(r.get("open_interest") or 0.0)})
    df = pd.DataFrame(out)
    if df.empty:
        return df
    # Average call and put at the same (expiry, strike) into one smile point.
    return (df.groupby(["asset", "expiry_ts", "strike"], as_index=False)
              .agg(iv=("iv", "mean"), forward=("forward", "mean"), oi=("oi", "sum")))


def fetch_chain(currency: str = "BTC") -> pd.DataFrame:
    d = get_json(f"{API}/get_book_summary_by_currency", {"currency": currency, "kind": "option"})
    return chain_from_summaries((d or {}).get("result", []))


def _smile_at(chain_e: pd.DataFrame, k: float) -> tuple[float, float]:
    """IV at strike k and its slope dIV/dK, by linear interpolation in strike.

    Outside the listed strikes the IV is held flat (slope 0) rather than
    extrapolated, which is the conservative choice.
    """
    c = chain_e.sort_values("strike")
    ks, ivs = c["strike"].values, c["iv"].values
    if len(ks) == 1:
        return float(ivs[0]), 0.0
    iv = float(np.interp(k, ks, ivs))
    if k <= ks[0] or k >= ks[-1]:
        return iv, 0.0
    j = int(np.searchsorted(ks, k))
    slope = float((ivs[j] - ivs[j - 1]) / (ks[j] - ks[j - 1]))
    return iv, slope


@dataclass
class Implied:
    prob: float           # P(S_T > K), risk-neutral
    prob_flat: float      # same without the skew correction (for transparency)
    iv: float             # interpolated IV at K
    forward: float        # interpolated forward at T
    expiries_used: list   # the one or two listed expiries bracketing T
    note: str


def prob_above(chain: pd.DataFrame, strike: float, t_target: float, now: float | None = None,
               asset: str = "BTC") -> Implied | None:
    """Options-implied P(price at ``t_target`` > ``strike``). None if T is out of range."""
    now = time.time() if now is None else now
    c = chain[chain["asset"] == asset]
    if c.empty or t_target <= now:
        return None
    exps = np.sort(c["expiry_ts"].unique())
    exps = exps[exps > now]
    if len(exps) == 0 or t_target > exps[-1]:
        return None
    tau = (t_target - now) / YEAR

    # Each listed expiry gives (total variance, its K-derivative, forward).
    def at(e):
        ce = c[c["expiry_ts"] == e]
        iv, slope = _smile_at(ce, strike)
        te = (e - now) / YEAR
        return {"e": e, "te": te, "w": iv * iv * te, "dw": 2 * iv * slope * te,
                "F": float(ce["forward"].mean())}

    after = exps[exps >= t_target][0]
    before = exps[exps < t_target]
    if len(before) == 0:
        # Earlier than the first expiry: scale the first expiry's IV down in time
        # (constant IV), which is the usual short-end assumption.
        a = at(after)
        w, dw, F, used = a["w"] * tau / a["te"], a["dw"] * tau / a["te"], a["F"], [after]
    else:
        a, b = at(before[-1]), at(after)
        x = (tau - a["te"]) / (b["te"] - a["te"])     # 0 at the earlier expiry, 1 at the later
        w, dw = a["w"] + x * (b["w"] - a["w"]), a["dw"] + x * (b["dw"] - a["dw"])
        F, used = a["F"] + x * (b["F"] - a["F"]), [before[-1], after]

    w = max(w, 1e-10)
    sig_sqrt_t = math.sqrt(w)
    d1 = (math.log(F / strike) + w / 2) / sig_sqrt_t
    d2 = d1 - sig_sqrt_t
    n = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))       # standard normal CDF
    phi = lambda z: math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
    flat = n(d2)
    # Skew term written with total variance: dC/dw = F*phi(d1)/(2*sqrt(w)).
    skew = F * phi(d1) / (2 * sig_sqrt_t) * dw
    prob = min(1.0, max(0.0, flat - skew))
    iv_t = math.sqrt(w / tau)
    return Implied(prob=prob, prob_flat=flat, iv=iv_t, forward=F,
                   expiries_used=[pd.Timestamp(e, unit="s", tz="UTC").isoformat() for e in used],
                   note="risk-neutral (includes a risk premium); Deribit index, not the venue's settlement index")
