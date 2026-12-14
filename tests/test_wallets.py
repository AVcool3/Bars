"""Concentration and wash-trading measures."""
import numpy as np
import pandas as pd
import pytest

from bars.metrics import wallets as W


def test_washlike_share_counts_round_trips():
    # Wallet a buys 100 and sells 90 -> 180 round-trip shares; wallet b buys 10.
    t = pd.DataFrame({"wallet": ["a", "a", "b"], "side": [1, -1, 1], "size": [100.0, 90.0, 10.0],
                      "price": [0.5, 0.5, 0.5]})
    assert W.washlike_share(t) == pytest.approx(180 / 200)


def test_washlike_share_is_zero_for_one_way_traders():
    t = pd.DataFrame({"wallet": ["a", "b", "c"], "side": [1, 1, -1], "size": [5.0, 5.0, 5.0], "price": [0.5] * 3})
    assert W.washlike_share(t) == 0.0


def test_top_k_share():
    t = pd.DataFrame({"wallet": list("abcdefg"), "usd": [50, 10, 10, 10, 10, 5, 5.0],
                      "price": [0.5] * 7, "size": [1.0] * 7})
    assert W.top_k_share(t, k=1) == pytest.approx(0.5)
    assert W.top_k_share(t, k=5) == pytest.approx(0.9)


def test_wash_rings_finds_a_planted_closed_ring_and_ignores_normal_trading():
    rng = np.random.default_rng(0)
    rows = []
    # Normal market: 200 traders each trade with one market maker hub "mm".
    for i in range(400):
        rows.append(("mm", f"t{rng.integers(0, 200)}", float(rng.uniform(1, 20))))
    # Planted ring: x1, x2, x3 trade only with each other, lots of volume.
    ring = ["x1", "x2", "x3"]
    for _ in range(300):
        a, b = rng.choice(ring, 2, replace=False)
        rows.append((a, b, 50.0))
    fills = pd.DataFrame(rows, columns=["maker", "taker", "size"])
    rings = W.wash_rings(fills)
    assert len(rings) == 1
    assert rings[0]["wallets"] == ring
    assert rings[0]["internal_share"] == pytest.approx(1.0)


def test_wash_rings_ignores_several_market_makers_with_one_off_customers():
    """Regression: 3 market makers each serving 10 one-off takers is not a ring."""
    fills = pd.DataFrame([{"maker": f"mm{i % 3}", "taker": f"t{i}", "size": 10.0} for i in range(30)])
    assert W.wash_rings(fills) == []
    # ...but a real ring hidden among them is still found
    ring = pd.DataFrame([{"maker": f"r{i % 4}", "taker": f"r{(i + 1) % 4}", "size": 50.0} for i in range(40)])
    found = W.wash_rings(pd.concat([fills, ring], ignore_index=True))
    assert len(found) == 1 and set(found[0]["wallets"]) == {"r0", "r1", "r2", "r3"}
