"""The live reliability engine (bars/live.py), offline with hand-built models.

Checks the response contract after the "liquidity tier" pivot:
* consensus uses equal weights, so querying venue A or venue B with the same
  two prices gives the identical consensus (it used to depend on which venue
  was queried, because only the queried venue had a grade weight)
* disagreement is the range (max - min) with a low/medium/high label
* a market with too few trades, or with any tier input missing, gets no tier
* historical_frequency is keyed by price only and is present even with no tier
* move_interval_24h is null (with a warning) when the range is degenerate
"""
import math

import numpy as np
import pandas as pd
import pytest

from bars import live
from bars.grade import GradeV0
from bars.live import Fetchers, Models, reliability
from bars.metrics.consensus import logit_pool
from bars.metrics.conformal import CalibrationBands, MondrianConformal

NOW = 1_780_000_000.0


def tape(price: float, n: int = 120) -> pd.DataFrame:
    """n trades spread over the 6 days before NOW, ending at ``price``."""
    ts = np.linspace(NOW - 6 * 86400, NOW - 600, n)
    p = np.where(np.arange(n) % 2 == 0, price - 0.01, price + 0.01)
    p[-1] = price
    size = np.full(n, 20.0)
    df = pd.DataFrame({"ts": ts, "price": p, "size": size, "side": np.where(np.arange(n) % 2, 1, -1),
                       "wallet": [f"w{i % 25}" for i in range(n)]})
    df["usd"] = df["price"] * df["size"]
    return df


def candles(bid=0.59, ask=0.61) -> pd.DataFrame:
    ts = np.arange(NOW - 48 * 3600, NOW, 3600.0)
    return pd.DataFrame({"ts": ts, "bid": bid, "ask": ask, "volume": 10.0})


def tier_model(kalshi_inputs=("log_dollar_volume", "log_trades")) -> GradeV0:
    """A tiny GradeV0 with fixed stats, so tests do not depend on training."""
    st = {"log_dollar_volume": {"median": 6.0, "mean": 6.0, "std": 2.0},
          "log_trades": {"median": 3.0, "mean": 3.0, "std": 1.0},
          "quoted_spread": {"median": 0.02, "mean": 0.04, "std": 0.05}}
    return GradeV0.from_dict({
        "stats": {"kalshi": {k: st[k] for k in kalshi_inputs},
                  "polymarket": {k: st[k] for k in ("log_dollar_volume", "log_trades")}},
        "cuts": {"kalshi": [-0.5, 0.0, 0.5], "polymarket": [-0.5, 0.0, 0.5]}})


def models(**kw) -> Models:
    return Models(grade=kw.get("grade", tier_model()), bands=kw.get("bands"), move=kw.get("move"))


def fetchers(prices: dict, matched: dict, n_trades: int = 120, with_candles: bool = True) -> Fetchers:
    """prices: {venue: price of the queried market}; matched: {venue: list of other sources}."""
    return Fetchers(
        trades=lambda v, mid, since: tape(prices[v], n_trades),
        market=lambda v, mid: {"title": "Same question", "close_time": None, "category": None},
        candles=lambda v, mid, since: candles() if (with_candles and v == "kalshi") else None,
        sources=lambda v, mid, m: [dict(s) for s in matched[v]])


def test_consensus_is_identical_whichever_venue_is_queried():
    # Same two prices: Kalshi 60%, Polymarket 67%. Matched venues arrive without a grade.
    f = fetchers({"kalshi": 0.60, "polymarket": 0.67},
                 {"kalshi": [{"name": "Polymarket", "kind": "venue", "price": 0.67, "interval": None,
                              "grade": None, "note": "same outcome"}],
                  "polymarket": [{"name": "Kalshi", "kind": "venue", "price": 0.60, "interval": None,
                                  "grade": None, "note": "same outcome"}]})
    a = reliability("kalshi", "K", f, models(), now=NOW)
    b = reliability("polymarket", "P", f, models(), now=NOW)
    # the queried venue does get a tier, which used to give it more weight
    assert a["grade"] is not None and b["grade"] is not None
    assert a["consensus"] == b["consensus"]
    assert a["consensus"]["price"] == pytest.approx(logit_pool([0.60, 0.67]))
    assert a["consensus"]["method"] == "equal-weight log-odds pool"
    assert a["consensus"]["n_sources"] == 2
    assert [s["weight"] for s in a["sources"]] == [0.5, 0.5]
    assert a["disagreement"] == b["disagreement"] == {"value": 0.07, "level": "high", "measure": "range"}


def test_unusable_sources_get_no_weight_and_one_source_is_no_consensus():
    f = fetchers({"kalshi": 0.60},
                 {"kalshi": [{"name": "Settled", "kind": "venue", "price": 1.0, "interval": None, "grade": None},
                             {"name": "Missing", "kind": "venue", "price": None, "interval": None, "grade": None},
                             {"name": "Old", "kind": "forecast", "price": 0.3, "weight": 0.9, "grade": "A"}]})
    r = reliability("kalshi", "K", f, models(), now=NOW)
    assert [s["weight"] for s in r["sources"]] == [0.5, None, None, 0.5]   # fetcher's weight ignored
    f1 = fetchers({"kalshi": 0.60}, {"kalshi": []})
    r1 = reliability("kalshi", "K", f1, models(), now=NOW)
    assert r1["consensus"] is None
    assert r1["disagreement"] == {"value": None, "level": None, "measure": "range"}
    assert r1["sources"][0]["weight"] == 1.0


def test_too_few_trades_gives_no_tier():
    f = fetchers({"polymarket": 0.6}, {"polymarket": []}, n_trades=4)
    r = reliability("polymarket", "P", f, models(), now=NOW)
    assert r["grade"] is None and r["score"] is None and r["why"] == {}
    assert live.WARN_NO_TIER in r["warnings"]
    assert r["features"]["n_trades"] == 4


def test_missing_model_input_gives_no_tier_instead_of_imputing():
    # This Kalshi model uses quoted_spread; without candles it is NaN. GradeV0.score
    # would fill it with the training median; the live path must refuse.
    m = models(grade=tier_model(("log_dollar_volume", "log_trades", "quoted_spread")))
    no_book = reliability("kalshi", "K", fetchers({"kalshi": 0.6}, {"kalshi": []}, with_candles=False), m, now=NOW)
    assert no_book["grade"] is None and live.WARN_NO_TIER in no_book["warnings"]
    with_book = reliability("kalshi", "K", fetchers({"kalshi": 0.6}, {"kalshi": []}), m, now=NOW)
    assert with_book["grade"] in list("ABCD") and live.WARN_NO_TIER not in with_book["warnings"]
    assert with_book["score"] is not None and set(with_book["why"]) == {"log_dollar_volume", "log_trades",
                                                                        "quoted_spread"}


def test_grade_meaning_and_feature_keys():
    r = reliability("polymarket", "P", fetchers({"polymarket": 0.6}, {"polymarket": []}), models(), now=NOW)
    assert r["grade_meaning"].startswith("Liquidity tier: describes recent trading activity.")
    assert "did not predict which prices turn out wrong" in r["grade_meaning"]
    assert set(r["features"]) == {"dollar_volume", "n_trades", "hours_since_last_trade", "amihud",
                                  "roll_spread", "quoted_spread", "top5_wallet_share", "washlike_share",
                                  "thin_hours_share"}
    for gone in ("interval_90", "band_observed", "band_n"):
        assert gone not in r


def test_historical_frequency_is_by_price_and_present_without_a_tier():
    rng = np.random.default_rng(0)
    p = rng.uniform(0.6, 0.7, 300)
    y = (rng.random(300) < 0.7).astype(float)
    bands = CalibrationBands().fit(p, y, np.array(["A"] * 150 + ["D"] * 150))
    f = fetchers({"polymarket": 0.65}, {"polymarket": []}, n_trades=3)     # -> no tier
    r = reliability("polymarket", "P", f, models(bands=bands), now=NOW)
    assert r["grade"] is None
    h = r["historical_frequency"]
    assert set(h) == {"observed", "interval", "n", "pooled", "note"}
    assert h["n"] == 300 and h["pooled"] is True and h["observed"] == pytest.approx(y.mean())
    assert h["interval"][0] < h["observed"] < h["interval"][1]
    assert h["note"] == live.HISTORICAL_NOTE
    # no bands (or an empty price bin) -> null
    assert reliability("polymarket", "P", f, models(), now=NOW)["historical_frequency"] is None


def test_move_interval_is_off_by_default():
    # The shipped model's target was the price at close, not a 24 h move (docs/PIVOT.md),
    # so the live API shows no next-day range until it is retrained.
    f = fetchers({"polymarket": 0.6}, {"polymarket": []})
    ok = MondrianConformal()
    ok.q, ok.n = {"A": 0.05, "B": 0.05, "C": 0.05, "D": 0.05}, {g: 285 for g in "ABCD"}
    r = reliability("polymarket", "P", f, models(move=ok), now=NOW)
    assert r["move_interval_24h"] is None and live.WARN_MOVE_DISABLED in r["warnings"]


def test_move_interval_null_with_warning_when_degenerate(monkeypatch):
    monkeypatch.setattr(live, "MOVE_ENABLED", True)     # the range logic, for when it is switched back on
    f = fetchers({"polymarket": 0.6}, {"polymarket": []})
    grade = reliability("polymarket", "P", f, models(), now=NOW)["grade"]
    wide = MondrianConformal()
    wide.q, wide.n = {grade: 0.649}, {grade: 285}          # like the shipped A cell: 0-100%
    r = reliability("polymarket", "P", f, models(move=wide), now=NOW)
    assert r["move_interval_24h"] is None and live.WARN_NO_MOVE in r["warnings"]
    ok = MondrianConformal()
    ok.q, ok.n = {grade: 0.05}, {grade: 285}
    r = reliability("polymarket", "P", f, models(move=ok), now=NOW)
    assert r["move_interval_24h"] == [0.55, 0.65] and live.WARN_NO_MOVE not in r["warnings"]
    small = MondrianConformal()
    small.q, small.n = {grade: 0.05}, {grade: 12}
    r = reliability("polymarket", "P", f, models(move=small), now=NOW)
    assert r["move_interval_24h"] is None and live.WARN_NO_MOVE in r["warnings"]


def test_no_trades_falls_back_to_quote_without_tier_or_nan():
    f = Fetchers(trades=lambda v, i, s: pd.DataFrame(columns=["ts", "price", "size", "side"]),
                 market=lambda v, i: {"title": "t", "price": 0.4})
    r = reliability("kalshi", "X", f, models(), now=NOW)
    assert r["price"] == 0.4 and r["grade"] is None
    assert not any("inf" in w for w in r["warnings"])

    def finite(x):
        if isinstance(x, float):
            return math.isfinite(x)
        if isinstance(x, dict):
            return all(finite(v) for v in x.values())
        if isinstance(x, list):
            return all(finite(v) for v in x)
        return True
    assert finite(r)
