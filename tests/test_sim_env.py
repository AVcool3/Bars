"""The learning-attacker environment (simulation only)."""
import numpy as np
from gymnasium.utils.env_checker import check_env

from bars.sim.attacks import fit_grade
from bars.sim.env import ACTIONS, AttackEnv
from bars.sim.learn import MACROS, rollout


def _env(**kw):
    return AttackEnv(depth=5, budget=500, n_steps=4, grade=fit_grade(40, seed=1), **kw)


def test_env_passes_gymnasium_checker():
    check_env(_env(), skip_render_check=True)


def test_waiting_scores_zero_and_episode_ends():
    env = _env()
    obs, _ = env.reset(seed=0)
    assert obs.shape == (10,) and env.observation_space.contains(obs)
    for k in range(4):
        obs, r, term, trunc, info = env.step(0)
        assert term == (k == 3) and not trunc
    assert r == 0.0 and info["price_move"] == 0.0 and info["cost_usd"] == 0.0


def test_every_action_runs_and_macros_roll_out():
    env = _env()
    env.reset(seed=1)
    for a in range(len(ACTIONS)):
        if env.k >= env.n_steps:          # episode over -> start a new one
            env.reset(seed=10 + a)
        obs, r, term, trunc, info = env.step(a)
        assert env.observation_space.contains(obs)
    info = rollout(env, MACROS["pump_at_end"], seed=2)
    # cost can be negative: if the market was below p_true, buying was a good trade.
    assert np.isfinite(info["reward"]) and np.isfinite(info["cost_usd"])
