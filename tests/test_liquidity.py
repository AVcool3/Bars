"""Liquidity measures against values we can work out by hand or simulate exactly."""
import numpy as np
import pandas as pd
import pytest

from bars.metrics import liquidity as L


def tape(prices, sizes=None, ts=None):
    n = len(prices)
    return pd.DataFrame({"ts": ts if ts is not None else np.arange(n) * 60.0,
                         "price": prices, "size": sizes if sizes is not None else np.ones(n),
                         "side": np.ones(n)})


def test_roll_recovers_a_known_spread():
    # True value fixed at 0.50; trades bounce randomly between bid 0.48 and ask 0.52.
    # Roll's estimator should recover the 0.04 spread.
    rng = np.random.default_rng(1)
    side = rng.choice([-1, 1], 20000)
    est = L.roll_spread(tape(0.50 + side * 0.02))
    assert est == pytest.approx(0.04, rel=0.05)


def test_roll_is_zero_for_a_trend_and_nan_when_too_short():
    assert L.roll_spread(tape(np.linspace(0.1, 0.9, 50))) == pytest.approx(0.0, abs=1e-9)
    assert np.isnan(L.roll_spread(tape([0.5, 0.6, 0.5])))


def test_amihud_is_larger_when_the_same_moves_need_fewer_dollars():
    hours = np.arange(10) * 3600.0
    prices = np.tile([0.4, 0.5], 5)
    thin = L.amihud(tape(prices, sizes=np.full(10, 1.0), ts=hours))
    thick = L.amihud(tape(prices, sizes=np.full(10, 100.0), ts=hours))
    assert thin == pytest.approx(100 * thick)


def test_staleness_counts_only_trades_before_the_snapshot():
    t = tape([0.5, 0.5, 0.5], ts=np.array([0.0, 3600.0, 99999.0]))
    assert L.staleness_hours(t, at=7200.0) == pytest.approx(1.0)
    assert L.staleness_hours(t.iloc[:0], at=7200.0) == float("inf")


def test_thin_hours_and_weekend_shares():
    # 1970-01-03 00:30 UTC is a Saturday at 00:30 -> both thin-hours and weekend.
    sat_night = 2 * 86400 + 1800
    # 1970-01-05 15:00 UTC is a Monday afternoon -> neither.
    mon_day = 4 * 86400 + 15 * 3600
    t = tape([0.5, 0.5], sizes=[3.0, 1.0], ts=np.array([sat_night, mon_day], float))
    assert L.thin_hours_share(t) == pytest.approx(0.75)
    assert L.weekend_share(t) == pytest.approx(0.75)


def test_herfindahl_bounds():
    assert L.size_herfindahl(tape([0.5] * 4, sizes=[1, 1, 1, 1])) == pytest.approx(0.25)
    assert L.size_herfindahl(tape([0.5] * 4, sizes=[0, 0, 0, 5])) == pytest.approx(1.0)


def test_dollar_volume_prefers_the_venue_usd_column():
    t = tape([0.5, 0.5], sizes=[10, 10])
    assert L.dollar_volume(t) == pytest.approx(10.0)
    assert L.dollar_volume(t.assign(usd=[1.0, 2.0])) == pytest.approx(3.0)
