"""Manipulation flags: computed only from the past, fire on pushes, quiet on normal markets."""
import numpy as np
import pandas as pd
import pytest

from bars import flags as F
from bars.sim.synthetic import T0, market

S = T0 + 7 * 86400


def tape():
    return market(0.5, 20.0, np.random.default_rng(0))


def test_future_trades_ignored():
    t = tape()
    base = F.flag_features(t, S)
    fut = pd.concat([t, pd.DataFrame({"ts": [S + 1, S + 60], "price": [0.99, 0.01], "size": [1e6, 1e6],
                                      "side": [1, -1], "wallet": ["x", "y"], "usd": [1e6, 1e4]})])
    assert F.flag_features(fut, S) == pytest.approx(base, nan_ok=True)


def test_last_minute_push_is_flagged():
    t = tape()
    push = pd.DataFrame({"ts": S - np.arange(1, 21) * 60.0, "price": 0.8, "size": 5000.0, "side": 1,
                         "wallet": [f"new{i}" for i in range(20)], "usd": 4000.0})
    normal, pushed = F.flag_features(t, S), F.flag_features(pd.concat([t, push]), S)
    assert pushed["final_hour_share"] > normal["final_hour_share"] + 0.5
    assert pushed["new_wallet_share"] > normal["new_wallet_share"]
    th = {"polymarket": {"final_hour_share": 0.2, "new_wallet_share": 0.5, "last_vs_vwap": 0.1}}
    w = F.warnings_for(pushed, th, "polymarket")
    assert any("last hour" in x for x in w)
    assert F.warnings_for(normal, th, "polymarket") == [] or all("last hour" not in x for x in F.warnings_for(normal, th, "polymarket"))


def test_kalshi_style_tape_without_wallets_or_usd():
    t = tape().drop(columns=["wallet", "usd"])
    f = F.flag_features(t, S)
    assert np.isnan(f["new_wallet_share"]) and np.isfinite(f["final_hour_share"])


def test_thresholds_give_about_five_percent():
    rng = np.random.default_rng(1)
    df = pd.DataFrame({"venue": "polymarket", "final_hour_share": rng.random(1000),
                       "last_vs_vwap": rng.random(1000), "new_wallet_share": rng.random(1000)})
    th = F.fit_thresholds(df)
    rate = np.mean([(df[k] > th["polymarket"][k]).mean() for k in F.SIGNALS])
    assert rate == pytest.approx(0.05, abs=0.01)
    assert F.any_flag(df, th).mean() == pytest.approx(1 - 0.95 ** 3, abs=0.03)
