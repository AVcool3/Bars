"""Real (network) fetchers for the live API. Tests use fakes instead.

Venues:
* kalshi     id = market ticker, e.g. KXFEDDECISION-27JAN-C25
* polymarket id = conditionId (0x...)
* gemini     id = instrumentSymbol, e.g. GEMI-BTC2612142200-HI47600 (quote only, no trade tape)

Extra sources (``sources``):
* Kalshi/Gemini BTC & ETH price thresholds -> the matching contract on the
  other venue + Deribit options-implied probability.
* Everything else -> none yet (Polymarket<->Kalshi political matching is the
  next item in docs/ROADMAP.md; it needs a reviewed mapping table).

Results are cached for 60 s so a page with many badges does not hammer venues.
"""

from __future__ import annotations

import time
from functools import wraps

import pandas as pd

from ..data import kalshi_history as kh
from ..data import polymarket as pm
from ..data.kalshi import RestClient
from ..live import Fetchers
from ..sources import deribit as D
from ..sources.match import best_match, from_gemini, from_kalshi

GEMINI = "https://api.gemini.com/v1/prediction-markets/events"
TTL = 60.0
_client = RestClient()
_cache: dict = {}


def cached(fn):
    @wraps(fn)
    def wrap(*args):
        key = (fn.__name__,) + tuple(round(a, -1) if isinstance(a, float) else a for a in args
                                     if not isinstance(a, dict))
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
        val = fn(*args)
        _cache[key] = (time.time(), val)
        return val
    return wrap


# --- Kalshi -----------------------------------------------------------------

@cached
def _kalshi_market(ticker):
    d = _client.get(f"/markets/{ticker}") or {}
    return d.get("market", {})


@cached
def _cutoffs():
    return kh.cutoffs(_client)


def _gemini_events():
    d = pm.get_json(GEMINI, {"limit": 100, "category": "Crypto"})
    return d.get("data", d) if isinstance(d, dict) else (d or [])


_gemini_events = cached(_gemini_events)


def _gemini_contract(symbol):
    for e in _gemini_events():
        for c in e.get("contracts", []):
            if c.get("instrumentSymbol") == symbol:
                return e, c
    return None, None


def market(venue, mid):
    if venue == "kalshi":
        m = _kalshi_market(mid)
        return {"title": " ".join(x for x in (m.get("title"), m.get("subtitle")) if x),
                "close_time": m.get("close_time"), "category": None, "raw": m,
                "price": float(m["last_price_dollars"]) if m.get("last_price_dollars") else None}
    if venue == "polymarket":
        d = pm.get_json(f"{pm.GAMMA}/markets", {"condition_ids": mid}) or []
        m = d[0] if d else {}
        return {"title": m.get("question"), "close_time": m.get("endDate"), "category": None, "raw": m}
    if venue == "gemini":
        e, c = _gemini_contract(mid)
        if not c:
            return {}
        p = c.get("prices", {})
        bid, ask = p.get("bestBid"), p.get("bestAsk")
        mid_px = (float(bid) + float(ask)) / 2 if bid and ask else None
        return {"title": f"{e['title']}: {c.get('label')}", "close_time": c.get("expiryDate"),
                "category": "crypto", "raw": {"event": e, "contract": c}, "price": mid_px}
    raise ValueError(f"unknown venue {venue}")


def trades(venue, mid, since):
    if venue == "kalshi":
        cut = _cutoffs()
        return kh.fetch_trades(_client, mid, int(since), int(time.time()), cut["trades_created_ts"])
    if venue == "polymarket":
        return pm.fetch_trades(mid, since)
    return pd.DataFrame(columns=["ts", "price", "size", "side"])   # Gemini: no public tape


def candles(venue, mid, since):
    if venue != "kalshi":
        return None
    m = _kalshi_market(mid)
    series = (m.get("event_ticker") or mid).split("-")[0]
    cut = _cutoffs()
    return kh.fetch_candles(_client, series, mid, int(since), int(time.time()),
                            cut["market_settled_ts"], int(time.time()))


@cached
def _kalshi_crypto(series):
    d = _client.get("/markets", {"series_ticker": series, "status": "open", "limit": 1000}) or {}
    return d.get("markets", [])


def sources(venue, mid, m):
    """Independent prices for the same question (see bars/sources/match.py)."""
    raw = (m or {}).get("raw") or {}
    spec = from_kalshi(raw) if venue == "kalshi" else (
        from_gemini(raw.get("event", {}), raw.get("contract", {})) if venue == "gemini" else None)
    if spec is None or spec.kind != "price_above":
        return []
    out = []
    if venue == "kalshi":
        cands = [(from_gemini(e, c), c) for e in _gemini_events() for c in e.get("contracts", [])]
        hit = best_match(spec, [(s, c) for s, c in cands if s])
        if hit:
            c, r = hit
            p = c.get("prices", {})
            if p.get("bestBid") and p.get("bestAsk"):
                out.append({"name": "Gemini", "kind": "venue", "grade": None,
                            "price": (float(p["bestBid"]) + float(p["bestAsk"])) / 2,
                            "interval": [float(p["bestBid"]), float(p["bestAsk"])],
                            "note": "; ".join(["bid/ask midpoint"] + r["warnings"])})
    if venue == "gemini":
        series = "KXBTCD" if spec.asset == "BTC" else "KXETHD"
        cands = [(from_kalshi(k), k) for k in _kalshi_crypto(series)]
        hit = best_match(spec, [(s, k) for s, k in cands if s])
        if hit:
            k, r = hit
            bid, ask = float(k.get("yes_bid_dollars") or 0), float(k.get("yes_ask_dollars") or 0)
            if ask > 0:
                out.append({"name": "Kalshi", "kind": "venue", "grade": None, "price": (bid + ask) / 2,
                            "interval": [bid, ask], "note": "; ".join(["bid/ask midpoint"] + r["warnings"])})
    try:
        imp = D.prob_above(_deribit(spec.asset), spec.strike, spec.settle_ts, asset=spec.asset)
    except Exception:          # options feed down: show the other sources anyway
        imp = None
    if imp:
        out.append({"name": "Deribit options", "kind": "options-implied", "grade": None,
                    "price": imp.prob, "interval": None,
                    "note": f"IV {imp.iv:.0%}; {imp.note}"})
    return out


@cached
def _deribit(asset):
    return D.fetch_chain(asset)


def real() -> Fetchers:
    return Fetchers(trades=trades, market=market, candles=candles, sources=sources)
