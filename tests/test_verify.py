"""Tests for bars/verify.py (claim verification). All offline: fake fetchers.

The main scenario is the one an outside review used to motivate the product:
"Prediction markets imply a 64% probability that the Federal Reserve cuts
rates in March", checked against a Kalshi contract that pays only on EXACTLY
a 25 bp cut.
"""

import math

import pandas as pd
import pytest

from bars import verify as V

NOW = pd.Timestamp("2026-12-16T15:00:00Z").timestamp()
H = 3600


def contract(**kw):
    """A Kalshi-style Fed bucket contract; override any field."""
    base = {"title": "Will the Federal Reserve Cut rates by 25bps at their March 2027 meeting?",
            "label": "Cut 25bps",
            "rules": "If the Federal Reserve does a Cut of 25bps on March 17, 2027, then the market resolves to Yes.",
            "status": "open", "close_time": "2027-03-17T17:55:00Z", "url": None,
            "bid": 0.57, "ask": 0.59, "last": 0.58, "last_trade_ts": NOW - 0.8 * H, "event_id": "KXFEDDECISION-27MAR"}
    base.update(kw)
    return base


SIBLINGS = [
    contract(label="Cut >25bps", title="Will the Federal Reserve Cut rates by >25bps at their March 2027 meeting?",
             bid=0.05, ask=0.07, last=0.06),
    contract(label="Hike 0bps", title="Will the Federal Reserve Hike rates by 0bps at their March 2027 meeting?",
             bid=0.33, ask=0.35, last=0.34),
]


def fetchers(c=None, siblings=SIBLINGS, cross=()):
    return V.VerifyFetchers(contract=lambda v, i: c if c is not None else contract(),
                            siblings=lambda v, i, cc: list(siblings),
                            cross_venue=lambda v, i, cc: list(cross))


def by_id(res):
    return {k["id"]: k for k in res["checks"]}


# --- parsing -------------------------------------------------------------------

@pytest.mark.parametrize("text,want", [
    ("Markets imply a 64% chance", 0.64), ("about 64 percent", 0.64), ("trading at 58¢", 0.58),
    ("12.5% odds", 0.125), ("no number here", None), ("", None),
])
def test_parse_probability(text, want):
    assert V.parse_probability(text) == want


@pytest.mark.parametrize("text,want", [
    ("the Fed cuts rates", ("C", 25, math.inf)),
    ("a 25 bp cut by the Fed", ("C", 25, 25)),
    ("Cut 25bps", ("C", 25, 25)),
    ("Cut >25bps", ("C", 50, math.inf)),
    ("50+ bps decrease", ("C", 50, math.inf)),
    ("50 bps decrease", ("C", 50, 50)),
    ("a half-point cut in rates", ("C", 50, 50)),
    ("25+ bps increase", ("H", 25, math.inf)),
    ("the Fed raises rates by at least 25 bp", ("H", 25, math.inf)),
    ("No change", ("0", 0, 0)),
    ("Hike 0bps", ("0", 0, 0)),
    ("the Fed holds rates", ("0", 0, 0)),
    ("Bitcoin above $100,000", None),
])
def test_fed_terms(text, want):
    assert V.fed_terms(text) == want


# --- the review's example ---------------------------------------------------------

def test_fed_cut_claim_matching_the_bucket_sum_is_ok():
    # "The Fed cuts" = 25 bp OR more. Buckets: 25 bp (58%) + >25 bp (6%) = 64%,
    # so a sentence saying 64% is RIGHT even though this one contract is at 58%.
    claim = "Prediction markets imply a 64% probability that the Federal Reserve cuts rates in March."
    res = V.verify("kalshi", "KXFEDDECISION-27MAR-C25", fetchers(), claim=claim, now=NOW)
    c = by_id(res)
    assert res["verdict"] == "ok", res
    assert c["contract_terms"]["status"] == "pass"
    assert "add up to about 64%" in c["contract_terms"]["detail"]
    assert c["price"]["status"] == "pass"
    assert "this bucket: 58%" in c["price"]["detail"]


def test_fed_cut_claim_quoting_one_bucket_needs_correction():
    # The common error: quoting the 25 bp bucket (58%) as the chance of ANY cut.
    claim = "Prediction markets imply a 58% probability that the Federal Reserve cuts rates in March."
    res = V.verify("kalshi", "KXFEDDECISION-27MAR-C25", fetchers(), claim=claim, now=NOW)
    c = by_id(res)
    assert res["verdict"] == "needs_correction"
    assert c["contract_terms"]["status"] == "fail"
    assert "exactly 25 bp" in c["contract_terms"]["detail"]
    assert "64%" in c["contract_terms"]["detail"]
    assert c["price"]["status"] == "fail"          # 58% is one bucket, not the sum
    assert "adds up to about 64%" in c["price"]["detail"]
    assert c["freshness"]["status"] == "pass"
    assert "Kalshi" in res["suggested_text"] and "58%" in res["suggested_text"]
    assert "64%" in res["suggested_text"] and "15:00 UTC" in res["suggested_text"]
    assert res["quote"] == {"last": 0.58, "bid": 0.57, "ask": 0.59, "mid": 0.58,
                            "last_trade_age_hours": 0.8, "as_of": "2026-12-16T15:00:00+00:00"}


def test_accurate_claim_is_ok():
    claim = "Kalshi traders put a 25 bp Fed cut in March at 58%."
    res = V.verify("kalshi", "X", fetchers(), claim=claim, stated_as_of="2026-12-16T14:30:00Z", now=NOW)
    c = by_id(res)
    assert res["verdict"] == "ok", res
    assert c["contract_terms"]["status"] == "pass"
    assert c["price"]["status"] == "pass"
    assert c["stated_time"]["status"] == "pass"


def test_wrong_direction_fails():
    res = V.verify("kalshi", "X", fetchers(), claim="58% chance the Fed hikes in March", now=NOW)
    assert by_id(res)["contract_terms"]["status"] == "fail"
    assert "hike" in by_id(res)["contract_terms"]["detail"]


def test_wrong_month_fails():
    res = V.verify("kalshi", "X", fetchers(), claim="58% chance of a 25 bp Fed cut in January", now=NOW)
    c = by_id(res)["contract_terms"]
    assert c["status"] == "fail" and "January" in c["detail"] and "March" in c["detail"]


def test_price_close_but_outside_book_warns():
    res = V.verify("kalshi", "X", fetchers(), claim="a 25 bp Fed cut in March at 61%", now=NOW)
    assert by_id(res)["price"]["status"] == "warn"


# --- market state ------------------------------------------------------------------

def test_stale_market_is_a_caveat_not_an_error():
    # Changed after the claim benchmark's dev set: an accurately quoted price on a
    # barely-trading market is not an error in the sentence, so this only warns.
    res = V.verify("kalshi", "X", fetchers(contract(last_trade_ts=NOW - 5 * 24 * H)),
                   claim="a 25 bp Fed cut in March at 58%", now=NOW)
    assert by_id(res)["freshness"]["status"] == "warn"
    assert "barely trading" in by_id(res)["freshness"]["detail"]
    assert res["verdict"] == "ok"


# --- sentence parsing (added after the benchmark dev set) ---------------------------

def test_from_x_to_y_reads_the_current_number():
    assert V.parse_probability("Recession odds have fallen from 70%, a record high, to 18% as of Saturday") == 0.18
    assert V.parse_probability("rose from 35% to 67% by June") == 0.67
    assert V.parse_probability("72% now, up from 60% last week") == 0.72      # first number is current


def test_bounds_and_other_units():
    assert V.parse_bound("an advantage of more than 80 percent") == ">="
    assert V.parse_bound("the Democratic price remained below 20 percent") == "<="
    assert V.parse_bound("at 64%") is None
    assert V.parse_probability("beziffert Polymarket auf ganze 92 Prozent") == 0.92


def test_bound_passes_when_market_is_on_the_right_side():
    c = contract(bid=0.84, ask=0.86, last=0.85)
    res = V.verify("kalshi", "X", fetchers(c, siblings=[]), claim="more than 80% chance X happens", now=NOW)
    assert by_id(res)["price"]["status"] == "pass"
    res = V.verify("kalshi", "X", fetchers(c, siblings=[]), claim="more than 90% chance X happens", now=NOW)
    assert by_id(res)["price"]["status"] == "fail"


def test_fed_cut_higher_than_25():
    assert V.fed_terms("a 16% chance of a cut higher than 25 bps") == ("C", 50.0, math.inf)


def test_recent_range_in_as_of_mode():
    # "As of" checks accept the price range around the stated time (+-2 pts).
    c = contract(bid=0.74, ask=0.76, last=0.75)
    c.update(recent_low=0.74, recent_high=0.79, recent_label="that day and the day before")
    res = V.verify("kalshi", "X", fetchers(c, siblings=[]), claim="Kalshi had it at 81%", now=NOW)
    assert by_id(res)["price"]["status"] == "pass"
    res = V.verify("kalshi", "X", fetchers(c, siblings=[]), claim="Kalshi had it at 84%", now=NOW)
    assert by_id(res)["price"]["status"] == "fail"


def test_month_only_checked_against_a_month_the_contract_names():
    c = contract(title="Which party will win the Senate?", label=None, close_time="2026-11-03T00:00:00Z",
                 bid=0.52, ask=0.54, last=0.53)
    res = V.verify("kalshi", "X", fetchers(c, siblings=[]),
                   claim="Democrats moved ahead on September 14, reaching 53 percent", now=NOW)
    assert by_id(res)["contract_terms"]["status"] != "fail"


def test_wide_spread_warns():
    res = V.verify("kalshi", "X", fetchers(contract(bid=0.40, ask=0.70, last=0.55)),
                   claim="a 25 bp Fed cut in March at 55%", now=NOW)
    assert by_id(res)["freshness"]["status"] == "warn"
    assert "spread is wide" in by_id(res)["freshness"]["detail"]


def test_settled_market_fails_status():
    res = V.verify("kalshi", "X", fetchers(contract(status="settled")), claim="58%", now=NOW)
    assert by_id(res)["market_status"]["status"] == "fail"


def test_no_quote_cannot_verify():
    res = V.verify("kalshi", "X", fetchers(contract(bid=None, ask=None, last=None, last_trade_ts=None)),
                   claim="58%", now=NOW)
    assert res["verdict"] == "cannot_verify"
    assert res["suggested_text"] is None


def test_unknown_market_cannot_verify():
    f = V.VerifyFetchers(contract=lambda v, i: None)
    res = V.verify("kalshi", "NOPE", f, claim="58%", now=NOW)
    assert res["verdict"] == "cannot_verify" and res["checks"] == []


def test_old_quote_warns():
    res = V.verify("kalshi", "X", fetchers(), claim="a 25 bp Fed cut in March at 58%",
                   stated_as_of="2026-12-15T09:00:00Z", now=NOW)
    assert by_id(res)["stated_time"]["status"] == "warn"


# --- generic contracts -------------------------------------------------------------------

def test_threshold_mismatch_warns():
    c = contract(title="Bitcoin above $95,000 on Dec 31?", label="$95,000 or above",
                 rules="Resolves Yes if the BTC index is above 95,000 at 5pm ET on December 31, 2026.",
                 close_time="2026-12-31T22:00:00Z", bid=0.40, ask=0.42, last=0.41)
    res = V.verify("kalshi", "X", fetchers(c, siblings=[]), claim="41% chance bitcoin tops $100,000 by December 31", now=NOW)
    t = by_id(res)["contract_terms"]
    assert t["status"] == "warn" and "100000" in t["detail"]


def test_negated_claim_warns():
    c = contract(title="Will Congress pass the bill by June?", label=None, rules="Resolves Yes if...",
                 close_time="2027-06-30T00:00:00Z", bid=0.30, ask=0.32, last=0.31)
    res = V.verify("polymarket", "0x1", fetchers(c, siblings=[]), claim="31% chance Congress won't pass the bill by June", now=NOW)
    assert by_id(res)["contract_terms"]["status"] == "warn"
    assert "NO side" in by_id(res)["contract_terms"]["detail"]


def test_unparsed_terms_show_rules():
    c = contract(title="Will X happen?", label=None, rules="Resolves Yes if X happens before July 1, 2027.",
                 close_time="2027-07-01T00:00:00Z")
    res = V.verify("polymarket", "0x1", fetchers(c, siblings=[]), claim="58% chance X happens", now=NOW)
    t = by_id(res)["contract_terms"]
    assert t["status"] == "unknown" and "Resolves Yes if X happens" in t["detail"]


# --- cross-venue ------------------------------------------------------------------------

def test_cross_venue_exact_gap_warns_and_is_in_suggestion():
    cross = [{"venue": "polymarket", "id": "0xabc", "title": "Fed decision in March?", "price": 0.62,
              "equivalence": "exact", "reasons": ["reviewed match"]}]
    res = V.verify("kalshi", "X", fetchers(cross=cross), claim="a 25 bp Fed cut in March at 58%", now=NOW)
    x = by_id(res)["cross_venue"]
    assert x["status"] == "warn" and "4 pts apart" in x["detail"]
    assert "Polymarket has the same question at 62%" in res["suggested_text"]


def test_cross_venue_unconfirmed_lists_reasons():
    cross = [{"venue": "gemini", "id": "G", "title": "t", "price": 0.58, "equivalence": "unconfirmed",
              "reasons": ["settlement index not published"]}]
    res = V.verify("kalshi", "X", fetchers(cross=cross), claim="a 25 bp Fed cut in March at 58%", now=NOW)
    x = by_id(res)["cross_venue"]
    assert x["status"] == "warn" and "settlement index not published" in x["detail"]
    assert "Gemini" not in res["suggested_text"]      # unconfirmed matches are never quoted as the same


def test_response_shape():
    res = V.verify("kalshi", "X", fetchers(), claim="58%", now=NOW)
    assert set(res) >= {"verdict", "headline", "checks", "market", "quote", "cross_venue", "suggested_text", "as_of"}
    assert [k["id"] for k in res["checks"]] == ["price", "freshness", "stated_time", "market_status",
                                                "contract_terms", "cross_venue"]
    assert all(k["status"] in ("pass", "warn", "fail", "unknown") for k in res["checks"])


# --- HTTP route --------------------------------------------------------------------------

def test_verify_route():
    from fastapi.testclient import TestClient
    from bars.api.app import create_app
    from bars.live import Fetchers

    app = create_app(fetchers=Fetchers(trades=lambda *a: None, market=lambda *a: {}),
                     verify_fetchers=fetchers())
    cl = TestClient(app)
    r = cl.post("/v1/verify", json={"venue": "kalshi", "market_id": "KXFEDDECISION-27MAR-C25",
                                     "claim": "Markets imply a 58% chance the Fed cuts rates in March"})
    assert r.status_code == 200
    assert r.json()["verdict"] == "needs_correction"
    assert cl.post("/v1/verify", json={"venue": "nyse", "market_id": "X"}).status_code == 400
    assert cl.post("/v1/verify", json={"venue": "kalshi", "market_id": "X", "stated_probability": 2}).status_code == 422
