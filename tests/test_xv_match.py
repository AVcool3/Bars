"""Study 2 stage 1 (bars/xv_match.py): blind metadata and candidate pairs.

* The allowlists drop every price, volume, result and actual-close field,
  including fields a venue might add in future (allowlist, not blocklist).
* Kalshi markets group into events correctly.
* Candidate proposals need a nearby date and shared words or names.
* Outcome pairing is one-to-one and only uses Polymarket Yes/No markets.
"""
import json

from bars import xv_match as XM

KALSHI_MARKET = {
    "ticker": "KXMAYORNYC-25-ZM", "event_ticker": "KXMAYORNYC-25", "title": "Who will win the NYC mayoral race?",
    "yes_sub_title": "Zohran Mamdani", "rules_primary": "Resolves Yes if...",
    "expected_expiration_time": "2025-11-05T15:00:00Z", "open_time": "2025-06-01T00:00:00Z",
    # Fields that must never survive:
    "result": "yes", "settlement_value_dollars": "1.00", "expiration_value": "Mamdani",
    "last_price_dollars": "0.93", "volume_fp": "123", "close_time": "2025-11-05T03:00:00Z",
    "settlement_ts": "2025-11-05T04:00:00Z", "status": "settled", "brand_new_outcome_field": "yes",
}


def test_kalshi_allowlist_drops_everything_outcome_related():
    s = XM.strip_kalshi(KALSHI_MARKET, "KXMAYORNYC")
    for bad in ("result", "settlement_value_dollars", "expiration_value", "last_price_dollars",
                "volume_fp", "close_time", "settlement_ts", "status", "brand_new_outcome_field"):
        assert bad not in s
    assert s["yes_sub_title"] == "Zohran Mamdani" and s["series"] == "KXMAYORNYC"


def test_poly_allowlist_drops_prices_results_and_close_times():
    e = {"id": "9", "slug": "nyc-mayor", "title": "NYC mayor", "volume": 1e6, "closedTime": "x",
         "tags": [{"label": "Politics"}],
         "markets": [{"conditionId": "0xa", "groupItemTitle": "Zohran Mamdani", "outcomes": '["Yes", "No"]',
                      "outcomePrices": '["1", "0"]', "lastTradePrice": 0.99, "umaResolutionStatus": "resolved",
                      "closedTime": "y", "volumeNum": 5, "bestBid": 0.9}]}
    s = XM.strip_poly_event(e)
    assert "volume" not in s and "closedTime" not in s and s["tags"] == ["Politics"]
    assert set(s["markets"][0]) == {"conditionId", "groupItemTitle", "outcomes"}


def _k(ticker, name, ev="KXMAYORNYC-25", title="Who will win the NYC mayoral race?", date="2025-11-05T15:00:00Z"):
    return XM.strip_kalshi({"ticker": ticker, "event_ticker": ev, "title": title, "yes_sub_title": name,
                            "expected_expiration_time": date}, ev.split("-")[0])


def _p(slug, title, names, date="2025-11-04T12:00:00Z", labels='["Yes", "No"]'):
    return {"id": slug, "slug": slug, "title": title, "endDate": date,
            "markets": [{"conditionId": f"c-{n}", "groupItemTitle": n, "outcomes": labels} for n in names]}


def test_kalshi_markets_group_into_events():
    ev = XM.kalshi_events([_k("A-1", "Zohran Mamdani"), _k("A-2", "Andrew Cuomo"),
                           _k("B-1", "Yes", ev="KXOTHER-25", title="Something else")])
    by = {e["event_ticker"]: e for e in ev}
    assert len(by["KXMAYORNYC-25"]["outcomes"]) == 2 and len(by["KXOTHER-25"]["outcomes"]) == 1


def test_candidates_need_a_close_date_and_shared_words_or_names():
    k = XM.kalshi_events([_k("A-1", "Zohran Mamdani"), _k("A-2", "Andrew Cuomo"), _k("A-3", "Curtis Sliwa")])
    good = _p("nyc-mayor", "New York City Mayoral Election", ["Zohran Mamdani", "Andrew Cuomo", "Curtis Sliwa"])
    far = _p("nyc-mayor-old", "New York City Mayoral Election", ["Zohran Mamdani", "Andrew Cuomo"],
             date="2025-06-24T12:00:00Z")
    other = _p("pope", "Who will be the next Pope?", ["Pietro Parolin", "Luis Tagle"])
    got = XM.candidates(k, [good, far, other])
    assert [c["polymarket_event"] for c in got] == ["nyc-mayor"]


def test_outcome_pairs_by_name_are_one_to_one_and_yes_no_only():
    k = [_k("A-1", "Zohran Mamdani"), _k("A-2", "Andrew Cuomo"), _k("A-3", "Curtis Sliwa")]
    p = _p("nyc", "NYC", ["Zohran Mamdani", "Andrew Cuomo", "Eric Adams"])
    assert XM.outcome_pairs(k, p, "name") == [("A-2", "c-Andrew Cuomo"), ("A-1", "c-Zohran Mamdani")]
    # A name that appears twice on one side is ambiguous and dropped.
    p2 = _p("nyc", "NYC", ["Zohran Mamdani", "Zohran Mamdani", "Andrew Cuomo"])
    assert XM.outcome_pairs(k, p2, "name") == [("A-2", "c-Andrew Cuomo")]
    # Polymarket markets that are not Yes/No are never used.
    p3 = _p("x", "X", ["Zohran Mamdani"], labels='["Democratic", "Republican"]')
    assert XM.outcome_pairs(k, p3, "name") == []


def test_outcome_pairs_fed_codes_and_binary():
    k = [_k("KXFEDDECISION-25MAR-H0", ""), _k("KXFEDDECISION-25MAR-C25", ""), _k("KXFEDDECISION-25MAR-C26", "")]
    p = _p("fed-march", "Fed decision in March?", ["No change", "25 bps decrease", "50+ bps decrease", "25+ bps increase"])
    pairs = dict(XM.outcome_pairs(k, p, "fed"))
    assert pairs == {"KXFEDDECISION-25MAR-C25": "c-25 bps decrease", "KXFEDDECISION-25MAR-C26": "c-50+ bps decrease",
                     "KXFEDDECISION-25MAR-H0": "c-No change"}
    one = [_k("KXSHUT-25", "Yes")]
    assert XM.outcome_pairs(one, _p("shut", "Shutdown?", ["Shutdown"]), "binary") == [("KXSHUT-25", "c-Shutdown")]
    assert XM.outcome_pairs(k, p, "binary") == []          # binary needs exactly one market on each side
