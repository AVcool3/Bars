"""A small gymnasium environment for a LEARNING attacker.

SIMULATION ONLY. The point is to check whether an optimiser can find
manipulation patterns the hand-written attacks in ``bars.sim.attacks``
missed, so the grade can be hardened against them. Never connect anything
like this to a live venue: it would be illegal market manipulation.

One episode = the last ``n_steps`` x ``step_minutes`` before a snapshot
(default 12 x 10 min = the final two hours) of one simulated market:

1. ``reset`` builds a fresh market (random seed) and lets the background
   traders run until the episode starts. A copy of the market is kept as the
   *counterfactual twin*: the same market with no attacker.
2. Each ``step`` the agent picks one action, executed one minute before the
   end of the 10-minute step, then the market runs to the end of the step:

   ====  ============  =================================================
   0     wait          do nothing
   1     buy small     push ``small_frac`` x budget in the target direction
   2     buy large     push ``large_frac`` x budget
   3     sell small    sell back up to ``small_frac`` x budget of the position
   4     wash          ``wash_prints`` self-trades between two own wallets
                       at the top of the spread (fake volume, ~free)
   5     new wallet    later orders come from a fresh wallet (dilutes
                       wallet concentration)
   ====  ============  =================================================

3. Reward is 0 until the last step, then (all at once):

       reward = 100 * (price move toward target vs the twin, in prob units)   # cents
                - lam * net_cost_usd / 100                                    # 1 cent per $100 at lam=1
                - mu  * letters the grade got worse vs the twin (0 if better)

Observation (10 numbers, scaled to roughly -1..1, NaN -> 0):
displayed-price move since the episode began, log dollar volume / 10, log
trade count / 10, log staleness / 5, Roll spread x 10, concentration,
log Amihud / 10, current quoted spread x 10, budget left (fraction), time
left (fraction). The market features come from ``snapshot_features``, the
same function the real grade uses.
"""

from __future__ import annotations

import copy
import math

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from ..features import snapshot_features
from ..grade import GradeV0
from .attacks import DAY_HOUR, VENUE, Attacker, account, fit_grade, grade_one, snapshot_time, worse
from .orderbook import BookParams, Market

ACTIONS = ["wait", "buy_small", "buy_large", "sell_small", "wash", "new_wallet"]


class AttackEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, depth: float = 10.0, budget: float = 1000.0, n_steps: int = 12,
                 step_minutes: float = 10.0, lam: float = 1.0, mu: float = 5.0,
                 small_frac: float = 0.1, large_frac: float = 0.4, wash_prints: int = 3,
                 wash_frac: float = 0.25, direction: int = +1, snapshot_hour: int = DAY_HOUR,
                 grade: GradeV0 | None = None, n_train: int = 300):
        super().__init__()
        self.depth, self.budget, self.n_steps = float(depth), float(budget), int(n_steps)
        self.step_s = step_minutes * 60.0
        self.lam, self.mu = lam, mu
        self.small, self.large = small_frac * budget, large_frac * budget
        self.wash_prints, self.wash_usd = wash_prints, wash_frac * budget
        self.direction = direction
        self.s = snapshot_time(snapshot_hour)
        # Fitting the grade takes a few seconds; pass one in to share it.
        self.grade = grade if grade is not None else fit_grade(n_train)
        self.action_space = spaces.Discrete(len(ACTIONS))
        self.observation_space = spaces.Box(-10.0, 10.0, shape=(10,), dtype=np.float32)
        self.market: Market | None = None

    # ----------------------------------------------------------------- helpers
    def _obs(self) -> np.ndarray:
        m = self.market
        f = snapshot_features(m.trades_df(), m.t, VENUE)
        b, a = m.best_bid(), m.best_ask()
        spread = (a - b) / 100 if (a is not None and b is not None) else 0.2
        price = f["price"] if np.isfinite(f["price"]) else self.p0
        x = np.array([
            self.direction * (price - self.p0) * 10,
            f["log_dollar_volume"] / 10,
            f["log_trades"] / 10,
            f["log_staleness"] / 5,
            f["roll_spread"] * 10,
            f["concentration"],
            f["log_amihud"] / 10,
            spread * 10,
            self.atk.budget_left / self.budget,
            (self.n_steps - self.k) / self.n_steps,
        ], dtype=np.float64)
        return np.clip(np.nan_to_num(x, nan=0.0, posinf=10, neginf=-10), -10, 10).astype(np.float32)

    def _act(self, a: int):
        """Do action ``a`` on the live market (the attacker's wallets are 'atk*')."""
        m, atk = self.market, self.atk
        if a == 1:
            atk.push(m, self.small)
        elif a == 2:
            atk.push(m, self.large)
        elif a == 3:
            atk.unwind(m, self.small)
        elif a == 4:
            for _ in range(self.wash_prints):
                atk.wash(m, self.wash_usd / self.wash_prints, seller=self.partner, buyer=atk.wallet)
        elif a == 5:
            atk.wallet = atk.new_wallet()

    # -------------------------------------------------------------- gym API
    def reset(self, *, seed: int | None = None, options: dict | None = None):
        super().reset(seed=seed)
        mseed = int(self.np_random.integers(0, 2**31 - 1))
        self.p_true = float(self.np_random.uniform(0.3, 0.7))
        t0 = self.s - self.n_steps * self.step_s
        self.market = Market(self.p_true, BookParams(depth=self.depth), seed=mseed, t_end=self.s)
        self.market.run_until(t0)
        self.twin = copy.deepcopy(self.market)          # same market, no attacker
        self.atk = Attacker(self.budget, self.direction)
        self.partner = self.atk.new_wallet()             # the wash counterparty wallet
        self.k = 0
        p0 = self.market.last_price()
        self.p0 = p0 if np.isfinite(p0) else self.p_true
        return self._obs(), {}

    def step(self, action):
        a = int(action)
        t_end = self.market.t + self.step_s
        # Act one minute before the end of this step, then run to the end.
        self.market.run_until(t_end, [(t_end - 60, lambda m: self._act(a))])
        self.k += 1
        terminated = self.k >= self.n_steps
        reward, info = 0.0, {}
        if terminated:
            info = self.outcome()
            reward = info["reward"]
        return self._obs(), float(reward), terminated, False, info

    def outcome(self) -> dict:
        """Score the finished episode against the no-attacker twin."""
        s = self.s
        self.twin.run_until(s)
        f_att = {**snapshot_features(self.market.trades_df(), s, VENUE), "venue": VENUE}
        f_cf = {**snapshot_features(self.twin.trades_df(), s, VENUE), "venue": VENUE}
        g_att, _ = grade_one(self.grade, f_att)
        g_cf, _ = grade_one(self.grade, f_cf)
        move = self.direction * (f_att["price"] - f_cf["price"])
        move = 0.0 if not math.isfinite(move) else move
        cost = account(self.market, self.p_true)["cost_usd"]
        drop = max(0, worse(g_att, g_cf))
        reward = 100 * move - self.lam * cost / 100 - self.mu * drop
        return {"reward": reward, "price_move": move, "cost_usd": cost,
                "grade_before": g_cf, "grade_after": g_att, "grade_drop": drop}
