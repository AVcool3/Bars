"""Real (network) fetchers for claim verification (bars/verify.py). Tests use fakes.

Each function turns one venue's market into the small "contract" dict the
verifier understands:

    {title, label, rules, status ("open"|"closed"|"settled"), close_time, url,
     bid, ask, last (0-1), last_trade_ts (unix s), event_id}

* Kalshi: GET /markets/{ticker} (falls back to the historical endpoint for
  old markets), last trade from GET /markets/trades?limit=1, siblings = the
  other markets of the same event (e.g. every Fed bucket for one meeting).
* Polymarket: Gamma /markets?condition_ids=..., last trade from the data API,
  siblings = the other markets of the same Gamma event.
* Cross-venue: reuses the reliability fetchers' matching (bars/api/fetchers.py),
  which only ever uses the human-reviewed event table or the structured
  crypto matcher; nothing is guessed from titles.
"""

from __future__ import annotations

import time

from ..data import polymarket as pm
from ..verify import VerifyFetchers
from . import fetchers as F

KALSHI_STATUS = {"active": "open", "open": "open", "initialized": "open", "closed": "closed",
                 "settled": "settled", "finalized": "settled", "determined": "settled"}


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# --- Kalshi -------------------------------------------------------------------

def _kalshi_raw(ticker: str) -> dict:
    for path in (f"/markets/{ticker}", f"/historical/markets/{ticker}"):
        try:
            d = F._client.get(path) or {}
        except Exception:           # 404 on the endpoint that doesn't hold it
            d = {}
        if d.get("market"):
            return d["market"]
    return {}


def _kalshi_last_trade(ticker: str) -> float | None:
    try:
        d = F._client.get("/markets/trades", {"ticker": ticker, "limit": 1}) or {}
    except Exception:
        return None
    t = (d.get("trades") or [{}])[0].get("created_time")
    return pm.parse_time(t) if t else None


def _kalshi_contract(m: dict, with_last_trade: bool = True) -> dict:
    t = m.get("ticker")
    return {"title": m.get("title"), "label": m.get("yes_sub_title") or m.get("subtitle"),
            "rules": " ".join(x for x in (m.get("rules_primary"), m.get("rules_secondary")) if x) or None,
            "status": KALSHI_STATUS.get(m.get("status")), "close_time": m.get("close_time"),
            "url": None,   # Kalshi web URLs need the series slug; left out rather than guessed
            "bid": _f(m.get("yes_bid_dollars")), "ask": _f(m.get("yes_ask_dollars")),
            "last": _f(m.get("last_price_dollars")),
            "last_trade_ts": _kalshi_last_trade(t) if (with_last_trade and t) else None,
            "event_id": m.get("event_ticker"), "raw": m}


# --- Polymarket ------------------------------------------------------------------

def _poly_raw(cid: str) -> dict:
    for extra in ({}, {"closed": "true"}):          # closed markets need closed=true
        d = pm.get_json(f"{pm.GAMMA}/markets", {"condition_ids": cid, **extra}) or []
        if d:
            return d[0]
    return {}


def _poly_contract(m: dict, with_last_trade: bool = True) -> dict:
    closed = str(m.get("closed")).lower() == "true"
    status = ("settled" if pm.resolved_outcome(m) is not None else "closed") if closed else "open"
    last_ts = None
    if with_last_trade and m.get("conditionId"):
        tr = pm.fetch_trades(m["conditionId"], time.time() - 7 * 86400, max_pages=1)
        last_ts = float(tr.ts.max()) if len(tr) else None
    ev = (m.get("events") or [{}])[0]
    return {"title": m.get("question"), "label": m.get("groupItemTitle") or None,
            "rules": m.get("description"), "status": status, "close_time": m.get("endDate"),
            "url": f"https://polymarket.com/event/{ev['slug']}" if ev.get("slug") else None,
            "bid": _f(m.get("bestBid")), "ask": _f(m.get("bestAsk")), "last": _f(m.get("lastTradePrice")),
            "last_trade_ts": last_ts, "event_id": ev.get("slug"), "raw": m}


# --- the three fetchers ----------------------------------------------------------------

def contract(venue: str, mid: str) -> dict | None:
    if venue == "kalshi":
        m = _kalshi_raw(mid)
        return _kalshi_contract(m) if m else None
    if venue == "polymarket":
        m = _poly_raw(mid)
        return _poly_contract(m) if m else None
    return None                      # Gemini: quote-only, no rules text; not supported yet


def siblings(venue: str, mid: str, c: dict) -> list[dict]:
    """The other outcomes of the same event (no last-trade lookups: only prices are used)."""
    ev = c.get("event_id")
    if not ev:
        return []
    if venue == "kalshi":
        d = F._client.get("/markets", {"event_ticker": ev, "limit": 1000}) or {}
        return [_kalshi_contract(m, False) for m in d.get("markets", []) if m.get("ticker") != mid]
    if venue == "polymarket":
        return [_poly_contract(m, False) for m in F._poly_event(ev) if m.get("conditionId") != mid]
    return []


def cross_venue(venue: str, mid: str, c: dict) -> list[dict]:
    """Same question elsewhere, from the reviewed table / structured matcher."""
    try:
        srcs = F.sources(venue, mid, F.market(venue, mid))
    except Exception:                # a venue being down shouldn't break verification
        return []
    out = []
    for s in srcs or []:
        if s.get("kind") == "options-implied":
            out.append({"venue": "deribit", "id": None, "title": s.get("name"), "price": s.get("price"),
                        "equivalence": "different",
                        "reasons": ["options-implied probability for the same price level; not a contract"]})
            continue
        note = s.get("note") or ""
        # The matcher may report its own status; else only reviewed "same outcome" pairs count as exact.
        eq = s.get("equivalence") or ("exact" if note.startswith("same outcome") else "unconfirmed")
        out.append({"venue": (s.get("name") or "").lower(), "id": s.get("id"), "title": s.get("title"),
                    "price": s.get("price"), "equivalence": eq, "reasons": [note] if note else []})
    return out


def real() -> VerifyFetchers:
    return VerifyFetchers(contract=contract, siblings=siblings, cross_venue=cross_venue)


# --- "As of" mode: the market at a past moment (claim benchmark, old articles) -----------

def historical(t: float, date_only: bool = False) -> VerifyFetchers:
    """Fetchers that describe each market as it was at unix time ``t``.

    Prices come from bars/history.py (Kalshi trades + hourly bid/ask; Polymarket
    price history, no bid/ask). Status is "open" if t is before the close.
    Siblings are looked up only for Fed-style bucket contracts (the only place
    the verifier adds buckets), to keep the number of requests small.
    Cross-venue is not available for past moments, so it is always empty.

    Each contract also carries the price range "around" t (recent_low/high),
    the same definition the claim benchmark's labels use: the 6 hours before t;
    with ``date_only`` (only a date was given), that day and the day before
    (US Eastern); and when a sparse history has no point in the 6 hours, the
    last point before and the first point after t.
    """
    from .. import history as H
    from ..verify import fed_terms

    def around(snap: dict) -> tuple:
        if date_only:
            vals = [snap.get(k) for k in ("day_low", "day_high", "prev_day_low", "prev_day_high")]
            label = "that day and the day before"
        elif snap.get("window_low") is not None:
            vals = [snap.get("window_low"), snap.get("window_high")]
            label = "the 6 hours before"
        else:
            vals = [snap.get("last_trade_price"), snap.get("next_price")]
            label = "the points either side"
        vals = [v for v in vals if v is not None]
        return (min(vals), max(vals), label) if vals else (None, None, None)

    def as_contract(snap: dict | None) -> dict | None:
        if not snap:
            return None
        lo, hi, label = around(snap)
        return {"recent_low": lo, "recent_high": hi, "recent_label": label,
                "title": snap.get("title"), "label": snap.get("label"), "rules": snap.get("rules"),
                "status": snap.get("status_at_t"), "close_time": snap.get("close_time"), "url": None,
                "bid": snap.get("bid"), "ask": snap.get("ask"), "last": snap.get("last_trade_price"),
                "last_trade_ts": snap.get("last_trade_ts"), "event_id": snap.get("event_id")}

    def contract_at(venue, mid):
        return as_contract(H.snapshot(venue, mid, t))

    def siblings_at(venue, mid, c):
        if not (fed_terms(c.get("label")) or fed_terms(c.get("title"))) or not c.get("event_id"):
            return []
        if venue == "kalshi":
            ids = [m["ticker"] for m in H.kalshi_events(c["event_id"].split("-")[0], event=c["event_id"])
                   if m["ticker"] != mid]
        else:
            ids = [m.get("conditionId") for m in F._poly_event(c["event_id"]) if m.get("conditionId") != mid]
        return [x for x in (contract_at(venue, i) for i in ids[:12]) if x]

    return VerifyFetchers(contract=contract_at, siblings=siblings_at, cross_venue=lambda v, i, c: [])
