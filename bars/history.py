"""What did a market look like at a past moment?  (Kalshi and Polymarket)

Used by the claim benchmark (labellers look prices up with
``scripts/bench_tools.py price``) and by the verifier's "as of" mode
(``bars/api/verify_fetchers.historical``), so a sentence published on
2025-10-01 is checked against the market on 2025-10-01, not today.

``snapshot(venue, market_id, t, date_only=False)`` returns:

    {venue, id, title, label, rules, close_time, status_at_t ("open"|"closed"),
     last_trade_price, last_trade_ts      - last trade/price point before t
     bid, ask                             - quote at t (Kalshi hourly candle; Polymarket: none)
     day_low, day_high, day_points        - price range over the publication DAY
                                            (US Eastern) - used when only a date is known
     window_low, window_high              - range over t-6h .. t (when the time is known)
     source}                              - which data the prices came from

Data sources and their limits (written down so results can be audited):
* Kalshi: every public trade (``/markets/trades`` or ``/historical/trades``)
  and hourly candlesticks with the closing YES bid/ask of each hour.
* Polymarket: trades can't be filtered by time, so prices come from
  ``data-api /v2/prices-history`` (token-level series; old data comes in
  3-hour buckets). Points with ``resolution_seconds == 0`` are single
  ticks; they are counted but left out of the ranges (a stray 100% tick was seen). No historical bid/ask.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from .data import kalshi_history as kh
from .data import polymarket as pm
from .data.kalshi import RestClient

ET = ZoneInfo("America/New_York")
WINDOW_H = 6            # "around the time" window when the publication time is known
_client = RestClient()
_cut: dict = {}


def _cutoffs() -> dict:
    if not _cut:
        _cut.update(kh.cutoffs(_client))
    return _cut


def _ts(iso: str | None) -> float | None:
    return pm.parse_time(iso) if iso else None


def day_bounds(t: float) -> tuple[float, float]:
    """Start and end (unix s) of the US-Eastern calendar day containing t."""
    d = datetime.fromtimestamp(t, ET).date()
    start = datetime(d.year, d.month, d.day, tzinfo=ET)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def _ranges(series: pd.DataFrame, t: float) -> dict:
    """Last point before t, day range and the t-6h..t window range from a (ts, price) frame."""
    out = {"last_trade_price": None, "last_trade_ts": None, "day_low": None, "day_high": None,
           "day_points": 0, "window_low": None, "window_high": None,
           "prev_day_low": None, "prev_day_high": None, "next_price": None, "next_ts": None}
    if series is None or len(series) == 0:
        return out
    s = series.sort_values("ts")
    before = s[s.ts <= t]
    if len(before):
        out["last_trade_price"] = round(float(before.price.iloc[-1]), 4)
        out["last_trade_ts"] = float(before.ts.iloc[-1])
    a, b = day_bounds(t)
    day = s[(s.ts >= a) & (s.ts < b)]
    if len(day):
        out.update(day_low=round(float(day.price.min()), 4), day_high=round(float(day.price.max()), 4),
                   day_points=int(len(day)))
    w = s[(s.ts > t - WINDOW_H * 3600) & (s.ts <= t)]
    if len(w):
        out.update(window_low=round(float(w.price.min()), 4), window_high=round(float(w.price.max()), 4))
    pa, pb = day_bounds(a - 1)                       # the US-Eastern day before
    prev = s[(s.ts >= pa) & (s.ts < pb)]
    if len(prev):
        out.update(prev_day_low=round(float(prev.price.min()), 4), prev_day_high=round(float(prev.price.max()), 4))
    after = s[s.ts > t]
    if len(after):                                   # first point after t (for sparse histories)
        out.update(next_price=round(float(after.price.iloc[0]), 4), next_ts=float(after.ts.iloc[0]))
    return out


# --- Kalshi -----------------------------------------------------------------------

def kalshi_market(ticker: str) -> dict:
    for path in (f"/markets/{ticker}", f"/historical/markets/{ticker}"):
        try:
            d = _client.get(path) or {}
        except Exception:
            d = {}
        if d.get("market"):
            return d["market"]
    return {}


def kalshi_snapshot(ticker: str, t: float) -> dict | None:
    m = kalshi_market(ticker)
    if not m:
        return None
    a, b = day_bounds(t)
    lo, hi = int(min(a, t - 7 * 86400)), int(max(b, t + 3600))
    cut = _cutoffs()
    tr = kh.fetch_trades(_client, ticker, lo, hi, cut["trades_created_ts"])
    out = _ranges(tr[["ts", "price"]] if len(tr) else None, t)
    bid = ask = None
    close_ts = _ts(m.get("close_time")) or hi
    try:
        series = (m.get("event_ticker") or ticker).split("-")[0]
        c = kh.fetch_candles(_client, series, ticker, int(t - 3 * 3600), int(t + 3600),
                             cut["market_settled_ts"], int(close_ts))
        if c is not None and len(c):
            c = c[c.ts <= t + 1]
            if len(c):
                bid, ask = c.bid.iloc[-1], c.ask.iloc[-1]
                bid = None if pd.isna(bid) else round(float(bid), 4)
                ask = None if pd.isna(ask) else round(float(ask), 4)
    except Exception:
        pass
    return {"venue": "kalshi", "id": ticker, "title": m.get("title"),
            "label": m.get("yes_sub_title") or m.get("subtitle"),
            "rules": " ".join(x for x in (m.get("rules_primary"), m.get("rules_secondary")) if x) or None,
            "close_time": m.get("close_time"), "event_id": m.get("event_ticker"),
            "status_at_t": "open" if t < close_ts else "closed", "bid": bid, "ask": ask,
            "source": "kalshi trades + hourly candles", **out}


# --- Polymarket ------------------------------------------------------------------------

def poly_market(cid: str) -> dict:
    for extra in ({}, {"closed": "true"}):
        d = pm.get_json(f"{pm.GAMMA}/markets", {"condition_ids": cid, **extra}) or []
        if d:
            return d[0]
    return {}


def poly_series(token_id: str, start: float, end: float) -> pd.DataFrame:
    d = pm.get_json(f"{pm.DATA}/v2/prices-history", {"token_id": token_id, "start": int(start), "end": int(end)}) or {}
    rows = [{"ts": float(p["timestamp"]), "price": float(p["price"]), "res": p.get("resolution_seconds")}
            for p in d.get("data", [])]
    return pd.DataFrame(rows, columns=["ts", "price", "res"])


def poly_snapshot(cid: str, t: float) -> dict | None:
    m = poly_market(cid)
    if not m:
        return None
    try:
        yes_token = json.loads(m.get("clobTokenIds") or "[]")[0]
    except (ValueError, IndexError):
        yes_token = None
    a, b = day_bounds(t)
    s = poly_series(yes_token, min(a, t - 2 * 86400), max(b, t + 3600)) if yes_token else pd.DataFrame()
    # Single ticks (resolution_seconds == 0) can be stray values (a 100% point for a
    # market trading at 86% was seen), so they are left out of every range.
    ticks = int((s.res == 0).sum()) if len(s) else 0
    s = s[s.res != 0] if len(s) else s
    out = _ranges(s if len(s) else None, t)
    close_ts = _ts(m.get("closedTime")) or _ts(m.get("endDate"))
    ev = (m.get("events") or [{}])[0]
    return {"venue": "polymarket", "id": cid, "title": m.get("question"), "label": m.get("groupItemTitle") or None,
            "rules": m.get("description"), "close_time": m.get("endDate"), "event_id": ev.get("slug"),
            "status_at_t": "open" if (close_ts is None or t < close_ts) else "closed", "bid": None, "ask": None,
            "source": f"polymarket prices-history ({len(s)} points, {ticks} single ticks)", **out}


def price_series(venue: str, market_id: str, start: float, end: float) -> list[tuple[float, float]]:
    """(unix ts, price) points between start and end: Kalshi trades, or Polymarket
    price-history points (single ticks left out, as in poly_snapshot)."""
    if venue == "kalshi":
        tr = kh.fetch_trades(_client, market_id, int(start), int(end), _cutoffs()["trades_created_ts"])
        pts = [] if tr is None or not len(tr) else list(zip(tr.ts.astype(float), tr.price.astype(float)))
    elif venue == "polymarket":
        m = poly_market(market_id)
        try:
            tok = json.loads(m.get("clobTokenIds") or "[]")[0]
        except (ValueError, IndexError):
            return []
        s = poly_series(tok, start, end)
        s = s[s.res != 0] if len(s) else s
        pts = list(zip(s.ts, s.price)) if len(s) else []
    else:
        raise ValueError(f"unknown venue {venue}")
    return sorted((float(a), round(float(b), 4)) for a, b in pts if start <= a <= end)


def prior_range(venue: str, market_id: str, t: float, hours: float = 72) -> dict:
    """Price range over the ``hours`` before t (used for the `stale` label), plus
    a coarse hourly path so a labeller can see when the price was where."""
    pts = price_series(venue, market_id, t - hours * 3600, t)
    if not pts:
        return {"points": 0, "low": None, "high": None, "hourly": []}
    hourly: dict[int, tuple[float, float]] = {}
    for ts_, pr in pts:                       # last point in each hour-long bucket
        hourly[int((ts_ - (t - hours * 3600)) // 3600)] = (ts_, pr)
    # hours_before = how long before t that bucket's last point was (1 decimal)
    return {"points": len(pts), "low": min(p for _, p in pts), "high": max(p for _, p in pts),
            "hourly": [{"hours_before": round((t - x) / 3600, 1), "last": v}
                       for _, (x, v) in sorted(hourly.items())]}


def snapshot(venue: str, market_id: str, t: float) -> dict | None:
    if venue == "kalshi":
        return kalshi_snapshot(market_id, t)
    if venue == "polymarket":
        return poly_snapshot(market_id, t)
    raise ValueError(f"unknown venue {venue}")


def parse_when(s: str) -> tuple[float, bool]:
    """'2025-10-01' -> (noon ET that day, date_only=True); full ISO -> (that instant, False)."""
    if len(s) == 10:
        d = datetime.fromisoformat(s)
        return datetime(d.year, d.month, d.day, 12, tzinfo=ET).timestamp(), True
    ts = pd.Timestamp(s)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    return ts.timestamp(), False


# --- Search (for labellers finding the market a sentence refers to) ---------------------

def search_polymarket(q: str, limit: int = 8) -> list[dict]:
    d = pm.get_json(f"{pm.GAMMA}/public-search", {"q": q, "limit_per_type": limit, "events_status": "all"}) or {}
    out = []
    for e in d.get("events", []) or []:
        for m in (e.get("markets") or [])[:30]:
            out.append({"event": e.get("title"), "event_slug": e.get("slug"), "question": m.get("question"),
                        "label": m.get("groupItemTitle"), "condition_id": m.get("conditionId"),
                        "end": m.get("endDate"), "closed": m.get("closed")})
    return out


_series: list = []


def search_kalshi(q: str, limit: int = 15) -> list[dict]:
    """Kalshi has no public text search: match words against series titles, then list their events."""
    if not _series:
        d = _client.get("/series", {"limit": 5000}) or {}
        _series.extend(d.get("series", []))
    words = [w.lower() for w in q.split() if len(w) > 2]
    scored = []
    for s in _series:
        title = f"{s.get('title', '')} {s.get('ticker', '')}".lower()
        hit = sum(w in title for w in words)
        if hit:
            scored.append((hit, s))
    scored.sort(key=lambda x: -x[0])
    return [{"series": s["ticker"], "title": s.get("title"), "category": s.get("category")}
            for _, s in scored[:limit]]


def kalshi_events(series: str, limit: int = 1000, event: str | None = None) -> list[dict]:
    """Markets of one series (open and settled), newest first; ``event`` narrows to one event."""
    out = []
    for status in (None, "settled"):
        p = {"series_ticker": series, "limit": limit}
        if event:
            p = {"event_ticker": event, "limit": limit}
        if status:
            p["status"] = status
        d = {}
        for path in ("/markets", "/historical/markets"):     # old markets live in the historical store
            try:
                got = _client.get(path, p) or {}
            except Exception:
                got = {}
            d.setdefault("markets", []).extend(got.get("markets", []))
        for m in d.get("markets", []):
            out.append({"ticker": m.get("ticker"), "event": m.get("event_ticker"), "title": m.get("title"),
                        "label": m.get("yes_sub_title"), "close_time": m.get("close_time"), "status": m.get("status")})
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: r["close_time"] or "", reverse=True):
        if r["ticker"] not in seen:
            seen.add(r["ticker"])
            uniq.append(r)
    return uniq
