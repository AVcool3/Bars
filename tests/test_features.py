"""No look-ahead: the most important property of the whole backtest."""
import numpy as np
import pandas as pd
import pytest

from bars.features import FEATURES, snapshot_features
from bars.sim.synthetic import T0, market


def _same(a, b):
    return (np.isnan(a) and np.isnan(b)) or a == pytest.approx(b)


@pytest.mark.parametrize("venue", ["kalshi", "polymarket"])
def test_time_travel_future_trades_and_candles_change_nothing(venue):
    rng = np.random.default_rng(0)
    trades = market(0.4, 5.0, rng)
    s = T0 + 7 * 86400
    candles = pd.DataFrame({"ts": [s - 3600, s, s + 3600], "bid": [0.38, 0.39, 0.01],
                            "ask": [0.42, 0.41, 0.99], "volume": [1, 1, 1]})
    before = snapshot_features(trades, s, venue, candles)
    # Add absurd trades AFTER the snapshot (price 0.99, huge size, new wallets),
    # and a trade exactly AT s (must also be excluded: "strictly before").
    future = pd.DataFrame({"ts": [s, s + 1, s + 3600, s + 80000], "price": [0.99] * 4,
                           "size": [1e6] * 4, "side": [1] * 4, "wallet": ["evil"] * 4,
                           "usd": [1e6] * 4})
    after = snapshot_features(pd.concat([trades, future], ignore_index=True), s, venue, candles)
    for f in FEATURES:
        assert _same(before[f], after[f]), f


def test_quoted_spread_uses_only_candles_that_ended_by_the_snapshot():
    trades = market(0.4, 5.0, np.random.default_rng(1))
    s = T0 + 7 * 86400
    candles = pd.DataFrame({"ts": [s - 3600, s + 3600], "bid": [0.38, 0.01], "ask": [0.42, 0.99],
                            "volume": [1, 1]})
    assert snapshot_features(trades, s, "kalshi", candles)["quoted_spread"] == pytest.approx(0.04)


def test_lookback_window_excludes_old_trades():
    s = T0 + 30 * 86400
    old = pd.DataFrame({"ts": [T0], "price": [0.5], "size": [1000.0], "side": [1]})
    recent = pd.DataFrame({"ts": [s - 3600], "price": [0.5], "size": [1.0], "side": [1]})
    f = snapshot_features(pd.concat([old, recent]), s, "kalshi")
    assert f["n_trades"] == 1 and f["dollar_volume"] == pytest.approx(0.5)
