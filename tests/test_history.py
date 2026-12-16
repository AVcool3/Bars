"""Offline tests for bars/history.py and the "as of" verify fetchers.

These never touch the network: every venue call is replaced with a fake
(monkeypatch), so they check OUR logic: which points count as "before t",
how the US-Eastern day and the 6-hour window are cut, that stray single ticks
are dropped from Polymarket ranges, and that the historical fetchers turn a
snapshot into the contract shape bars/verify.py expects.
"""
from datetime import datetime, timezone

import pandas as pd
import pytest

from bars import history as H
from bars.api import verify_fetchers as VF
from bars import verify as V

ET = H.ET


def ts(y, mo, d, h=0, mi=0, tz=ET):
    return datetime(y, mo, d, h, mi, tzinfo=tz).timestamp()


# --- small helpers ----------------------------------------------------------------

def test_day_bounds_are_us_eastern_calendar_days():
    # 03:00 UTC on 2 Oct = 23:00 ET on 1 Oct, so it belongs to 1 Oct (ET).
    t = datetime(2025, 10, 2, 3, 0, tzinfo=timezone.utc).timestamp()
    a, b = H.day_bounds(t)
    assert a == ts(2025, 10, 1) and b == ts(2025, 10, 2)


def test_parse_when_date_only_is_noon_eastern():
    t, date_only = H.parse_when("2025-10-01")
    assert date_only and t == ts(2025, 10, 1, 12)
    t2, d2 = H.parse_when("2025-10-01T14:05:00Z")
    assert not d2 and t2 == datetime(2025, 10, 1, 14, 5, tzinfo=timezone.utc).timestamp()
    # No zone given -> read as UTC, never as the machine's local time.
    assert H.parse_when("2025-10-01T14:05:00")[0] == t2


def test_ranges_use_only_points_before_t_for_last_and_window():
    t = ts(2025, 10, 1, 12)
    s = pd.DataFrame({"ts": [t - 8 * 3600, t - 3600, t + 3600, ts(2025, 10, 2, 1)],
                      "price": [0.40, 0.50, 0.70, 0.90]})
    r = H._ranges(s, t)
    assert r["last_trade_price"] == 0.50 and r["last_trade_ts"] == t - 3600
    # The day range covers the whole ET day (both before and after t)...
    assert (r["day_low"], r["day_high"], r["day_points"]) == (0.40, 0.70, 3)
    # ...the window is only the 6 hours up to t.
    assert (r["window_low"], r["window_high"]) == (0.50, 0.50)


def test_ranges_empty():
    r = H._ranges(None, 0)
    assert r["last_trade_price"] is None and r["day_points"] == 0


# --- Polymarket snapshot ----------------------------------------------------------------

def test_poly_snapshot_drops_single_ticks(monkeypatch):
    t = ts(2025, 10, 1, 12)
    monkeypatch.setattr(H, "poly_market", lambda cid: {
        "question": "Will Mamdani win?", "groupItemTitle": "", "description": "Resolves Yes if...",
        "endDate": "2025-11-04T12:00:00Z", "closedTime": "2025-11-05 03:00:00+00",
        "clobTokenIds": '["111", "222"]', "events": [{"slug": "nyc-mayor"}]})
    seen = {}

    def series(tok, a, b):
        seen["tok"] = tok
        return pd.DataFrame({"ts": [t - 7200, t - 3600, t - 1800], "price": [0.86, 1.0, 0.87],
                             "res": [10800, 0, 10800]})
    monkeypatch.setattr(H, "poly_series", series)
    snap = H.poly_snapshot("0xabc", t)
    assert seen["tok"] == "111"                      # the YES token
    assert snap["day_high"] == 0.87                  # the stray 1.0 tick is ignored
    assert snap["last_trade_price"] == 0.87
    assert snap["status_at_t"] == "open" and snap["event_id"] == "nyc-mayor"
    assert snap["bid"] is None and "1 single ticks" in snap["source"]


def test_poly_snapshot_closed_after_close_time(monkeypatch):
    monkeypatch.setattr(H, "poly_market", lambda cid: {"question": "Q", "endDate": "2025-01-01T00:00:00Z",
                                                        "clobTokenIds": "[]"})
    snap = H.poly_snapshot("0x1", ts(2025, 6, 1))
    assert snap["status_at_t"] == "closed" and snap["last_trade_price"] is None


def test_poly_snapshot_unknown_market(monkeypatch):
    monkeypatch.setattr(H, "poly_market", lambda cid: {})
    assert H.poly_snapshot("0x1", 0) is None


# --- Kalshi snapshot ---------------------------------------------------------------------

def test_kalshi_snapshot_takes_last_candle_at_or_before_t(monkeypatch):
    t = ts(2025, 11, 20, 14, 5)
    monkeypatch.setattr(H, "kalshi_market", lambda tk: {
        "title": "Will the Fed cut 25bps?", "yes_sub_title": "Cut 25bps", "rules_primary": "If cut by 25bps",
        "close_time": "2025-12-10T19:00:00Z", "event_ticker": "KXFEDDECISION-25DEC"})
    monkeypatch.setattr(H, "_cutoffs", lambda: {"trades_created_ts": 0, "market_settled_ts": 0})
    monkeypatch.setattr(H.kh, "fetch_trades", lambda *a: pd.DataFrame(
        {"ts": [t - 600, t + 600], "price": [0.35, 0.40]}))
    calls = {}

    def candles(client, series, ticker, a, b, settled, close):
        calls["series"] = series
        return pd.DataFrame({"ts": [t - 3600, t - 5, t + 3000], "bid": [0.30, 0.34, 0.39],
                             "ask": [0.31, 0.35, 0.41]})
    monkeypatch.setattr(H.kh, "fetch_candles", candles)
    snap = H.kalshi_snapshot("KXFEDDECISION-25DEC-C25", t)
    assert calls["series"] == "KXFEDDECISION"
    assert (snap["bid"], snap["ask"]) == (0.34, 0.35)   # the later candle is in the future
    assert snap["last_trade_price"] == 0.35
    assert snap["status_at_t"] == "open" and snap["label"] == "Cut 25bps"


def test_kalshi_snapshot_survives_candle_errors(monkeypatch):
    t = ts(2025, 11, 20, 14)
    monkeypatch.setattr(H, "kalshi_market", lambda tk: {"title": "T", "close_time": "2025-11-01T00:00:00Z"})
    monkeypatch.setattr(H, "_cutoffs", lambda: {"trades_created_ts": 0, "market_settled_ts": 0})
    monkeypatch.setattr(H.kh, "fetch_trades", lambda *a: pd.DataFrame(columns=["ts", "price"]))

    def boom(*a):
        raise RuntimeError("404")
    monkeypatch.setattr(H.kh, "fetch_candles", boom)
    snap = H.kalshi_snapshot("X", t)
    assert snap["bid"] is None and snap["status_at_t"] == "closed"


# --- "As of" verify fetchers ------------------------------------------------------------

def _snap(mid, label, price):
    return {"title": f"Will the Federal Reserve Cut rates by {label} at their December 2025 meeting?",
            "label": f"Cut {label}", "rules": None, "status_at_t": "open", "close_time": "2025-12-10T19:00:00Z",
            "bid": price - 0.005, "ask": price + 0.005, "last_trade_price": price,
            "last_trade_ts": T0 - 1800, "event_id": "KXFEDDECISION-25DEC"}


T0 = ts(2025, 11, 20, 14, 5)


def test_historical_fetchers_add_fed_buckets(monkeypatch):
    snaps = {"KXFEDDECISION-25DEC-C25": _snap("C25", "25bps", 0.345),
             "KXFEDDECISION-25DEC-C26": _snap("C26", ">25bps", 0.015)}
    monkeypatch.setattr(H, "snapshot", lambda v, i, t: snaps.get(i))
    monkeypatch.setattr(H, "kalshi_events", lambda series, event=None, limit=1000:
                        [{"ticker": k} for k in snaps])
    f = VF.historical(T0)
    c = f.contract("kalshi", "KXFEDDECISION-25DEC-C25")
    assert c["last"] == 0.345 and c["status"] == "open"
    sibs = f.siblings("kalshi", "KXFEDDECISION-25DEC-C25", c)
    assert len(sibs) == 1 and sibs[0]["last"] == 0.015
    assert f.cross_venue("kalshi", "X", c) == []
    # End to end: "35% chance the Fed cuts" matches 34.5% + 1.5% = 36% -> ok.
    res = V.verify("kalshi", "KXFEDDECISION-25DEC-C25", f,
                   claim="Prediction markets see a 35% chance the Fed cuts in December", now=T0)
    assert res["verdict"] == "ok", [(c["id"], c["status"], c["detail"]) for c in res["checks"]]


def test_historical_fetchers_skip_siblings_for_non_fed(monkeypatch):
    monkeypatch.setattr(H, "snapshot", lambda v, i, t: {"title": "Will Mamdani win?", "label": None,
                                                        "status_at_t": "open", "event_id": "nyc"})

    def no_call(*a, **k):
        raise AssertionError("should not look up siblings")
    monkeypatch.setattr(H, "kalshi_events", no_call)
    f = VF.historical(T0)
    assert f.siblings("kalshi", "X", f.contract("kalshi", "X")) == []


def test_historical_unknown_market_cannot_verify(monkeypatch):
    monkeypatch.setattr(H, "snapshot", lambda v, i, t: None)
    res = V.verify("polymarket", "0xnope", VF.historical(T0), claim="40% chance X", now=T0)
    assert res["verdict"] == "cannot_verify"


def test_prior_range_kalshi(monkeypatch):
    t = ts(2025, 11, 20, 14)
    monkeypatch.setattr(H, "_cutoffs", lambda: {"trades_created_ts": 0})
    monkeypatch.setattr(H.kh, "fetch_trades", lambda *a: pd.DataFrame(
        {"ts": [t - 80 * 3600, t - 50 * 3600, t - 49.5 * 3600, t - 600], "price": [0.9, 0.20, 0.22, 0.35]}))
    r = H.prior_range("kalshi", "X", t, 72)
    # The point 80 h before is outside the 72 h window.
    assert (r["points"], r["low"], r["high"]) == (3, 0.20, 0.35)
    assert r["hourly"][0] == {"hours_before": 49.5, "last": 0.22}   # last point in that hour
    assert r["hourly"][-1]["last"] == 0.35


def test_prior_range_empty(monkeypatch):
    monkeypatch.setattr(H, "poly_market", lambda cid: {})
    assert H.prior_range("polymarket", "0x1", 0)["points"] == 0


def test_ranges_previous_day_and_next_point():
    t = ts(2025, 10, 1, 12)
    s = pd.DataFrame({"ts": [ts(2025, 9, 30, 9), ts(2025, 9, 30, 20), t - 8 * 3600, t + 3600],
                      "price": [0.30, 0.34, 0.40, 0.45]})
    r = H._ranges(s, t)
    assert (r["prev_day_low"], r["prev_day_high"]) == (0.30, 0.34)
    assert r["next_price"] == 0.45 and r["window_low"] is None


def test_historical_recent_range(monkeypatch):
    snap = {"title": "T", "status_at_t": "open", "last_trade_price": 0.6, "next_price": 0.9,
            "window_low": None, "window_high": None, "day_low": 0.55, "day_high": 0.62,
            "prev_day_low": 0.5, "prev_day_high": 0.58}
    monkeypatch.setattr(H, "snapshot", lambda v, i, t: dict(snap))
    c = VF.historical(T0).contract("polymarket", "0x1")
    assert (c["recent_low"], c["recent_high"], c["recent_label"]) == (0.6, 0.9, "the points either side")
    c = VF.historical(T0, date_only=True).contract("polymarket", "0x1")
    assert (c["recent_low"], c["recent_high"]) == (0.5, 0.62)
    monkeypatch.setattr(H, "snapshot", lambda v, i, t: dict(snap, window_low=0.58, window_high=0.61))
    c = VF.historical(T0).contract("polymarket", "0x1")
    assert (c["recent_low"], c["recent_high"], c["recent_label"]) == (0.58, 0.61, "the 6 hours before")
