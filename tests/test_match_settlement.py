"""bars.sources.match must not call two contracts an "exact" match unless the
settlement facts that make them the same question are present on BOTH sides
and equal.

Outside review: two crypto contracts were reported as exact matches although
one side had no settlement index and/or no settlement time. ``compare`` used
to skip a check whenever either side was missing the field, so "unknown"
counted as "equal". Now a missing field gives the level "unconfirmed" plus a
``reasons`` entry naming what is missing.
"""

import pandas as pd

from bars.sources.match import EventSpec, best_match, compare, from_gemini, from_kalshi

T = pd.Timestamp("2026-12-14T22:00:00Z").timestamp()
KALSHI = {"ticker": "KXBTCD-26DEC1417-T57749.99", "strike_type": "greater", "floor_strike": 57749.99,
          "close_time": "2026-12-14T22:00:00Z"}


def spec(**kw):
    base = dict(kind="price_above", asset="BTC", strike=57_750.0, settle_ts=T, index="CF Benchmarks RTI")
    base.update(kw)
    return EventSpec(**base)


def test_all_fields_present_and_equal_is_exact():
    r = compare(spec(), spec())
    assert r["match"] == "exact" and r["reasons"] == [] and r["warnings"] == []


def test_missing_index_is_not_exact():
    # The reported case: a Gemini event without sourceDetails has no index.
    gem = from_gemini({"title": "BTC price on December 14", "category": "Crypto"},
                      {"strike": {"type": "above", "value": "57749.99"}, "expiryDate": "2026-12-14T22:00:00Z"})
    assert gem.index is None
    for a, b in ((from_kalshi(KALSHI), gem), (gem, from_kalshi(KALSHI)), (gem, gem)):
        r = compare(a, b)
        assert r["match"] == "unconfirmed"
        assert any("index" in x for x in r["reasons"])
        assert all(x in r["warnings"] for x in r["reasons"])   # shown to the user too


def test_missing_settlement_time_is_not_exact():
    for a, b in ((spec(settle_ts=None), spec()), (spec(), spec(settle_ts=None)),
                 (spec(settle_ts=None), spec(settle_ts=None))):
        r = compare(a, b)
        assert r["match"] == "unconfirmed"
        assert any("settlement time" in x for x in r["reasons"])


def test_missing_strike_is_not_exact():
    r = compare(spec(strike=None), spec())
    assert r["match"] == "unconfirmed" and any("strike" in x for x in r["reasons"])


def test_several_missing_fields_are_all_listed():
    r = compare(spec(index=None, settle_ts=None), spec())
    assert r["match"] == "unconfirmed" and len(r["reasons"]) == 2


def test_a_real_difference_still_refuses_even_if_something_is_missing():
    assert compare(spec(index=None), spec(strike=60_000.0))["match"] == "none"


def test_fed_decisions_need_the_same_meeting():
    a = from_kalshi({"ticker": "KXFEDDECISION-27JAN-C25"})            # no close_time
    b = from_kalshi({"ticker": "KXFEDDECISION-27MAR-C25"})
    assert compare(a, b)["match"] == "none"                            # different meetings
    r = compare(a, a)
    assert r["match"] == "unconfirmed" and any("settlement time" in x for x in r["reasons"])
    s = from_kalshi({"ticker": "KXFEDDECISION-27JAN-C25", "close_time": "2027-01-27T19:00:00Z"})
    assert compare(s, s)["match"] == "exact"
    assert compare(s, EventSpec("fed_decision", "FED", -25.0, s.settle_ts))["match"] == "unconfirmed"


def test_best_match_prefers_confirmed_over_unconfirmed():
    a = spec()
    cands = [(spec(index=None), "unconfirmed"), (spec(index="LS-LRRR-BTCUSD"), "near"), (spec(), "exact")]
    payload, r = best_match(a, cands)
    assert payload == "exact"
    payload, r = best_match(a, cands[:2])
    assert payload == "near" and r["match"] == "near"
    payload, r = best_match(a, cands[:1])
    assert payload == "unconfirmed" and r["reasons"]
