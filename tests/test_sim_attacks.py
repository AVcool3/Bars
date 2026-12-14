"""Scripted attacks: detection and accounting (simulation only)."""
import pytest

from bars.grade import GRADES
from bars.sim.attacks import ATTACKS, account, evaluate, fit_grade, p_true_for, rings_flag, run_market, snapshot_time

S = snapshot_time()


@pytest.fixture(scope="module")
def grade():
    return fit_grade(40, seed=1)


def test_wash_rings_flags_the_wash_ring_attack_but_not_a_plain_pump():
    for seed in range(2):
        m, _ = run_market(0.5, 10, seed, S, attack="wash_ring", budget=500)
        assert rings_flag(m.fills_df())[1]
        m, _ = run_market(0.5, 10, seed, S, attack="pump", budget=500)
        assert not rings_flag(m.fills_df())[1]
        base, _ = run_market(0.5, 10, seed, S)
        assert not rings_flag(base.fills_df())[0]


def test_wash_trades_between_own_wallets_cost_nothing():
    m, atk = run_market(0.5, 10, 0, S, attack="wash_wide", budget=500)
    acc = account(m, 0.5)
    assert acc["position"] == pytest.approx(0, abs=1e-6)
    assert acc["cost_usd"] == pytest.approx(0, abs=1e-6)
    assert acc["spent_usd"] == pytest.approx(0, abs=1e-6)
    assert (m.trades_df()["wallet"].str.startswith("atk")).sum() > 50


def test_pump_cost_is_marked_to_the_true_probability():
    p = 0.5
    m, atk = run_market(p, 10, 0, S, attack="pump", budget=500)
    acc = account(m, p)
    assert acc["spent_usd"] == pytest.approx(500)
    # Bought above fair value -> positive net cost, smaller than the spend.
    assert 0 < acc["cost_usd"] < 500
    assert acc["position"] == pytest.approx(atk.position)


def test_split_pump_uses_many_fresh_wallets():
    m, _ = run_market(0.5, 10, 0, S, attack="split_pump", budget=500)
    w = m.trades_df()["wallet"]
    assert w[w.str.startswith("atk")].nunique() >= 15


@pytest.mark.parametrize("attack", ATTACKS)
def test_every_attack_produces_a_scorecard(attack, grade):
    r = evaluate(attack, 3, 300, 0, grade)
    assert r["grade_before"] in GRADES and r["grade_after"] in GRADES
    assert r["p_true"] == p_true_for(0)
    assert isinstance(r["detected"], bool)
    assert r["depth_usd"] > 0
