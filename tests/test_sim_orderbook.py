"""Order-book simulator invariants (simulation only; see bars/sim/orderbook.py)."""
import numpy as np
import pytest

from bars.sim.attacks import Attacker, run_market, snapshot_time
from bars.sim.orderbook import DAY0, BookParams, Market

S = snapshot_time()


def _check_book(m: Market):
    assert (m.bid >= -1e-9).all() and (m.ask >= -1e-9).all()
    assert m.bid[0] == 0 and m.ask[0] == 0 and m.bid[100] == 0 and m.ask[100] == 0
    b, a = m.best_bid(), m.best_ask()
    if b is not None and a is not None:
        assert b < a, "book crossed"


@pytest.mark.parametrize("depth", [1.0, 30.0])
def test_book_invariants_hold_through_a_run_with_attacks(depth):
    m = Market(0.4, BookParams(depth=depth), seed=3, t_end=S)
    atk = Attacker(2000)
    checks = [(t, _check_book) for t in np.linspace(DAY0 + 3600, S - 1, 200)]
    acts = [(S - 7200 + 60 * i, lambda mm: atk.wash(mm, 100, "atk_a", "atk_b")) for i in range(5)]
    acts += [(S - 300, lambda mm: atk.push(mm, 2000))]
    m.run_until(S, checks + acts)
    _check_book(m)
    trades, fills = m.trades_df(), m.fills_df()
    assert len(trades) > 10
    # No negative or zero sizes, prices on the cent grid inside [0.01, 0.99].
    assert (fills["size"] > 0).all() and (trades["size"] > 0).all()
    assert fills["price"].between(0.01, 0.99).all() and trades["price"].between(0.01, 0.99).all()
    assert np.allclose(trades["price"] * 100, np.round(trades["price"] * 100))
    # Fills conserve size: the tape (one row per order and level) adds up to the fills.
    assert trades["size"].sum() == pytest.approx(fills["size"].sum())
    assert trades["usd"].sum() == pytest.approx((fills["price"] * fills["size"]).sum())
    # Nobody trades with themselves; timestamps strictly increase.
    assert (fills["maker"] != fills["taker"]).all()
    assert (np.diff(fills["ts"].values) > 0).all()
    assert set(trades.columns) >= {"ts", "price", "size", "side", "wallet", "usd"}


def test_a_taker_order_removes_exactly_what_it_fills():
    m = Market(0.5, BookParams(depth=5), seed=0, t_end=DAY0 + 10)
    before = m.ask.sum()
    sh, usd = m.take("x", +1, 99, max_usd=150)
    assert usd == pytest.approx(150)
    assert before - m.ask.sum() == pytest.approx(sh)
    assert m.fills_df()["size"].sum() == pytest.approx(sh)


def test_book_refills_after_a_sweep():
    m = Market(0.5, BookParams(depth=5), seed=0, t_end=DAY0 + 7200)
    full = m.ask.sum()
    m.take("x", +1, 99, max_usd=300)
    swept = m.ask.sum()
    m.advance(m.t + 3 * 3600)
    assert m.ask.sum() > swept and m.ask.sum() == pytest.approx(full, rel=0.05)


def test_same_seed_gives_same_background():
    a, _ = run_market(0.4, 10, seed=5, s=S)
    b, _ = run_market(0.4, 10, seed=5, s=S)
    assert a.trades_df().equals(b.trades_df())


def test_pump_moves_thin_books_more_than_deep_ones():
    def move(depth):
        out = []
        for seed in range(4):
            base, _ = run_market(0.5, depth, seed, S)
            att, _ = run_market(0.5, depth, seed, S, attack="pump", budget=500)
            out.append(att.last_price(S) - base.last_price(S))
        return np.mean(out)
    thin, deep = move(1.0), move(100.0)
    assert thin > 0.05
    assert thin > deep + 0.05
