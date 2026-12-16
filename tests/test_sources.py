"""Tests for multi-source bars: options-implied probability and contract matching.

The key check for the options maths: the probability of finishing above K must
equal minus the slope of call prices with respect to strike (Breeden &
Litzenberger). We price calls on the same interpolated smile and take a finite
difference, so the skew correction is checked, not just the textbook N(d2).
"""

import math

import numpy as np
import pandas as pd
import pytest

from bars.sources import deribit as D
from bars.sources.match import EventSpec, compare, from_gemini, from_kalshi

NOW = pd.Timestamp("2026-12-14T12:00:00Z").timestamp()
E1 = pd.Timestamp("2026-12-15T08:00:00Z").timestamp()
E2 = pd.Timestamp("2026-12-18T08:00:00Z").timestamp()


def chain(skew=-2e-6, F=50_000.0):
    """Two expiries; IV falls with strike (negative skew), like real BTC."""
    rows = []
    for e in (E1, E2):
        for k in np.arange(40_000, 60_001, 1_000):
            rows.append({"asset": "BTC", "expiry_ts": e, "strike": float(k),
                         "iv": 0.55 + skew * (k - F), "forward": F, "oi": 1.0})
    return pd.DataFrame(rows)


def call_price(ch, k, t):
    """Undiscounted Black call using the same interpolation as prob_above."""
    imp = D.prob_above(ch, k, t, now=NOW)
    w = imp.iv ** 2 * (t - NOW) / D.YEAR
    F = imp.forward
    d1 = (math.log(F / k) + w / 2) / math.sqrt(w)
    n = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
    return F * n(d1) - k * n(d1 - math.sqrt(w))


def test_parse_instrument():
    m = D.parse_instrument("BTC-18DEC26-50000-C")
    assert m["asset"] == "BTC" and m["strike"] == 50000 and m["type"] == "C"
    assert m["expiry_ts"] == E2
    assert D.parse_instrument("garbage") is None


def test_flat_smile_gives_textbook_answer():
    ch = chain(skew=0.0)
    imp = D.prob_above(ch, 50_000, E2, now=NOW)
    assert imp.prob == pytest.approx(imp.prob_flat)
    assert imp.prob < 0.5          # at-the-money: N(-sigma*sqrt(t)/2) is just under 50%


@pytest.mark.parametrize("k", [45_500, 50_500, 55_500])
def test_skew_correction_matches_call_spread(k):
    ch, t, h = chain(), (E1 + E2) / 2, 10.0
    imp = D.prob_above(ch, k, t, now=NOW)
    fd = -(call_price(ch, k + h, t) - call_price(ch, k - h, t)) / (2 * h)
    assert imp.prob == pytest.approx(fd, abs=2e-3)
    if k == 50_500:   # near the money the skew correction is material (in the tails both are ~0 or ~1)
        assert imp.prob - imp.prob_flat > 0.002   # negative skew -> more weight above the money than flat vol says


def test_probability_falls_as_strike_rises():
    ch = chain()
    ps = [D.prob_above(ch, k, E2, now=NOW).prob for k in range(42_000, 59_000, 1_000)]
    assert all(a >= b for a, b in zip(ps, ps[1:]))


def test_out_of_range_returns_none():
    ch = chain()
    assert D.prob_above(ch, 50_000, E2 + 86400, now=NOW) is None     # after last expiry
    assert D.prob_above(ch, 50_000, NOW - 1, now=NOW) is None         # in the past
    before_first = D.prob_above(ch, 50_000, NOW + 3600, now=NOW)       # before the first expiry
    assert before_first is not None and 0.4 < before_first.prob < 0.6


def test_chain_from_summaries_averages_call_and_put():
    rows = [{"instrument_name": "BTC-18DEC26-50000-C", "mark_iv": 50, "underlying_price": 49_000},
            {"instrument_name": "BTC-18DEC26-50000-P", "mark_iv": 52, "underlying_price": 49_000},
            {"instrument_name": "BTC-18DEC26-51000-C", "mark_iv": None, "underlying_price": 49_000}]
    c = D.chain_from_summaries(rows)
    assert len(c) == 1 and c.iv.iloc[0] == pytest.approx(0.51)


# --- matching -------------------------------------------------------------

KALSHI = {"ticker": "KXBTCD-26DEC1417-T57749.99", "strike_type": "greater", "floor_strike": 57749.99,
          "close_time": "2026-12-14T22:00:00Z"}
GEM_EVENT = {"title": "BTC price on December 14", "category": "Crypto",
             "sourceDetails": {"index": "LS-LRRR-BTCUSD"}}


def gem(strike, expiry="2026-12-14T22:00:00.000Z"):
    return {"strike": {"type": "above", "value": str(strike)}, "expiryDate": expiry}


def test_kalshi_and_gemini_same_question_warn_on_index():
    a, b = from_kalshi(KALSHI), from_gemini(GEM_EVENT, gem(57750))
    r = compare(a, b)
    assert r["match"] == "near"
    assert any("index" in w for w in r["warnings"])


def test_different_strike_or_time_is_refused():
    a = from_kalshi(KALSHI)
    assert compare(a, from_gemini(GEM_EVENT, gem(60_000)))["match"] == "none"
    assert compare(a, from_gemini(GEM_EVENT, gem(57750, "2026-12-15T22:00:00Z")))["match"] == "none"


def test_fed_codes():
    s = from_kalshi({"ticker": "KXFEDDECISION-27JAN-C25", "close_time": "2027-01-27T19:00:00Z"})
    assert s.kind == "fed_decision" and s.strike == -25 and s.extra["meeting"] == "27JAN"
    h = from_kalshi({"ticker": "KXFEDDECISION-27JAN-H0", "close_time": "2027-01-27T19:00:00Z"})
    assert compare(s, h)["match"] == "none"          # a cut and a hold are different questions
    assert compare(s, s)["match"] == "exact"


def test_unknown_contracts_are_not_forced():
    assert from_kalshi({"ticker": "KXSOMETHING-1"}) is None
    assert from_gemini({"category": "Sports", "title": "x"}, gem(1)) is None


@pytest.mark.network
def test_live_deribit_chain_is_sane():
    ch = D.fetch_chain("BTC")
    assert len(ch) > 100 and ch.iv.between(0.05, 5).all()


def test_best_match_picks_one_closest_contract():
    from bars.sources.match import best_match
    a = from_kalshi(KALSHI)
    cands = [(from_gemini(GEM_EVENT, gem(k)), k) for k in (57_650, 57_750, 57_800, 57_850)]
    payload, r = best_match(a, cands)
    assert payload == 57_750
    assert best_match(a, [(from_gemini(GEM_EVENT, gem(57_900)), 1)]) is None   # 0.26% away: refused


# --- political event map ---------------------------------------------------

def test_name_normalisation():
    from bars.sources.event_map import norm_name
    assert norm_name("J.D. Vance") == norm_name("JD Vance") == "jd vance"
    assert norm_name("Éric Zemmour") == "eric zemmour"
    assert norm_name("Alexandria Ocasio-Cortez") == norm_name("alexandria ocasio cortez".replace(" cortez", "-cortez"))
    assert norm_name(None) == ""


def test_pair_outcomes_matches_by_name_and_skips_ambiguous():
    from bars.sources.event_map import pair_outcomes
    k = [{"yes_sub_title": "J.D. Vance", "t": 1}, {"yes_sub_title": "Gavin Newsom", "t": 2},
         {"yes_sub_title": "Josh Shapiro", "t": 3}, {"yes_sub_title": "Josh Shapiro", "t": 4}]
    p = [{"groupItemTitle": "JD Vance", "c": "a"}, {"groupItemTitle": "Gavin Newsom", "c": "b"},
         {"groupItemTitle": "Josh Shapiro", "c": "c"}, {"groupItemTitle": "Someone Else", "c": "d"}]
    pairs = pair_outcomes(k, p)
    assert [(a["t"], b["c"]) for a, b in pairs] == [(2, "b"), (1, "a")]   # Shapiro is ambiguous on Kalshi


def test_event_map_lookup():
    from bars.sources.event_map import event_for_kalshi, event_for_polymarket
    assert event_for_kalshi("KXPRESNOMD-28-GNEW")["id"] == "us-pres-2028-dem-nominee"
    assert event_for_kalshi("KXPRESNOMD-280-X") is None          # prefix must end at a dash
    assert event_for_polymarket("presidential-election-winner-2028")["category"] == "politics"


def test_fed_outcomes_pair_across_venues():
    from bars.sources.event_map import EVENTS, fed_outcome, pair_outcomes
    assert fed_outcome("C26") == fed_outcome("50+ bps decrease") == fed_outcome("Cut >25bps") == "C26"
    assert fed_outcome("No change") == fed_outcome("Fed maintains rate") == "H0"
    assert fed_outcome("25 bps increase") == "H25" and fed_outcome("banana") == ""
    # "25+" spans two buckets (25 bp and more), so it must not pair with either.
    assert fed_outcome("25+ bps increase") == "" and fed_outcome("25+ bps decrease") == ""
    ev = next(e for e in EVENTS if e["id"] == "fomc-2027-01")
    k = [{"ticker": f"KXFEDDECISION-27JAN-{c}"} for c in ("C26", "C25", "H0", "H25", "H26")]
    p = [{"groupItemTitle": t} for t in ("50+ bps decrease", "25 bps decrease", "No change",
                                          "25 bps increase", "50+ bps increase")]
    pairs = pair_outcomes(k, p, ev)
    assert len(pairs) == 5
    assert all(a["ticker"].endswith(fed_outcome(b["groupItemTitle"])) for a, b in pairs)
