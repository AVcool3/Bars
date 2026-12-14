"""A small limit order book (LOB) market around a known true probability.

SIMULATION ONLY. This module exists so we can study, offline, how easily a
displayed prediction-market price can be pushed around and whether the
Error Bars grade notices. The attack strategies built on top of it
(``bars.sim.attacks``) must never be run against a live market: doing that
is market manipulation, which is illegal (e.g. CEA / CFTC rules for Kalshi)
and against every venue's terms.

How the toy market works (all prices are in whole cents, 1..99):

* **The book.** Two arrays, ``bid[c]`` and ``ask[c]``, hold how many YES
  shares are resting at price ``c`` cents. Index = price in cents, so
  ``ask[52] = 300`` means "300 shares offered at $0.52".
* **Liquidity providers (LPs).** Market makers ("lp0", "lp1") quote a ladder
  of levels around their *center* price: asks from center+h upward, bids
  from center-h downward, ``lp_shares * depth`` shares per level. ``depth``
  is THE knob: depth 1 is a thin market, depth 100 a deep one. The half
  spread ``h`` is wider in thin markets (like real thin markets).
* **Resilience.** When someone eats through levels, the LPs do not refill
  instantly. Each level grows back toward its target size with time
  constant ``refill_minutes`` (slower overnight).
* **LPs learn from the tape.** After every trade the LP center moves a
  fraction ``lp_learning`` of the way toward the trade price (they cannot
  tell a manipulator from an informed trader). Between trades it relaxes
  back toward the LPs' own belief about the probability. This is what lets
  a pump leave a lasting mark.
* **Noise traders** arrive at random (Poisson) and buy or sell a random
  dollar amount with market orders. Their rate grows with depth and is
  lower during 00-12 UTC ("thin hours").
* **Informed traders** know ``p_true``. When they arrive and the book is
  mispriced by more than ``informed_edge`` they trade toward ``p_true``.
  They are what pulls a pumped price back.

Everything random in the background (who arrives when, with what size) is
drawn up-front from the seed. So two runs with the same seed, one with an
attacker and one without, see exactly the same background traders: the
difference between them is the attacker's effect ("common random numbers").

Outputs:

* ``Market.trades_df()``: one row per (taker order, price level), in the
  schema used everywhere in this repo: ts, price, size, side (+1 taker
  bought YES / -1 sold), wallet (the taker), usd.
* ``Market.fills_df()``: one row per maker/taker match with BOTH wallets,
  so ``bars.metrics.wallets.wash_rings`` can be applied (real Polymarket
  trade feeds only show the taker).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..metrics.consensus import sigmoid
from ..metrics.liquidity import logit
from .synthetic import T0

# Midnight UTC of the day containing synthetic.T0. Simulated markets start
# here, so "hour of day" is easy to reason about.
DAY0 = (T0 // 86400) * 86400

EPS = 1e-9          # sizes below this are treated as zero (float dust)
MIN_C, MAX_C = 1, 99  # allowed prices in cents ($0.01 .. $0.99)


@dataclass
class BookParams:
    """All the knobs of the toy market. Defaults are chosen to give thin
    markets a handful of trades a day and deep ones a few hundred."""

    depth: float = 10.0
    lp_shares: float = 25.0          # resting shares per LP level = lp_shares * depth
    lp_levels: int = 15              # how many price levels the LPs quote on each side
    n_lp: int = 2                    # number of LP wallets (they split the levels)
    half_spread_k: float = 4.0       # half spread in cents = max(1, round(k / sqrt(depth)))
    refill_minutes: float = 20.0     # resilience: time constant for a level to refill (daytime)
    lp_learning: float = 0.15        # how far the LP center moves toward each trade price (0..1)
    lp_reversion_hours: float = 6.0  # center relaxes back to the LP belief with this time constant
    belief_noise: float = 0.5        # LP belief error sd in log-odds at depth 1 (shrinks with depth)
    noise_rate: float = 0.5          # noise trades per hour at depth 1 (daily average)
    rate_exponent: float = 0.6       # rate grows like depth ** rate_exponent
    noise_usd: float = 3.0           # median noise trade in dollars at depth 1 (grows with sqrt(depth))
    noise_slippage_c: int = 5        # noise traders accept up to this many cents beyond the best price
    informed_ratio: float = 0.3      # informed arrivals per noise arrival
    informed_edge: float = 0.02      # informed traders act only if mispricing exceeds this
    informed_usd: float = 15.0       # max dollars per informed arrival at depth 1 (scales with depth)
    night_factor: float = 0.4        # activity & refill speed multiplier during 00-12 UTC
    n_noise_wallets: int | None = None  # size of the noise-trader wallet pool (default grows with depth)

    @property
    def half_spread(self) -> int:
        return max(1, int(round(self.half_spread_k / math.sqrt(self.depth))))

    @property
    def level_size(self) -> float:
        return self.lp_shares * self.depth


def activity(ts: float, night_factor: float) -> float:
    """Multiplier for trading activity at time ``ts``: low during 00-12 UTC.
    Day value is chosen so the 24h average is exactly 1."""
    hour = (ts // 3600) % 24
    return night_factor if hour < 12 else 2.0 - night_factor


class Market:
    """One simulated market. Typical use::

        m = Market(p_true=0.4, params=BookParams(depth=10), seed=1, t_end=s)
        m.run_until(s)                     # background traders only
        trades, fills = m.trades_df(), m.fills_df()

    Attackers act through ``take`` (market/limit order that executes now) and
    ``post`` (a resting limit order), usually scheduled via ``run_until(...,
    actions=[(time, function), ...])``.
    """

    def __init__(self, p_true: float, params: BookParams, seed: int, t_end: float,
                 t_start: float = DAY0):
        self.p_true = float(p_true)
        self.P = params
        self.t = float(t_start)
        self.t_start = float(t_start)
        rng = np.random.default_rng(seed)

        # LP belief: p_true plus an error that is larger in thin markets.
        # The LP center starts at the belief.
        self.z_belief = float(logit(p_true)) + rng.normal(0, params.belief_noise / math.sqrt(params.depth))
        self.z_center = self.z_belief

        # The book: index = price in cents. Only 1..99 are ever used.
        self.bid = np.zeros(101)
        self.ask = np.zeros(101)
        tb, ta = self._targets()
        self.bid[:], self.ask[:] = tb, ta
        # Resting orders that are NOT the LPs' (e.g. an attacker's limit order):
        # list of [side_of_resting_order (+1 bid / -1 ask), level, wallet, size].
        self.extra: list[list] = []

        # Output logs (lists of tuples; turned into DataFrames on demand).
        self.trades: list[tuple] = []   # (ts, price, size, side, taker_wallet, usd)
        self.fills: list[tuple] = []    # (ts, price, size, side, taker, maker, order_id)
        self._order_id = 0
        self._last_ts = self.t - 1.0

        self._make_background(rng, t_end)

    # ------------------------------------------------------------------ setup
    def _make_background(self, rng: np.random.Generator, t_end: float):
        """Draw every background arrival up-front (Poisson with a day/night rate).

        Uses "thinning": draw arrivals at the peak rate, then keep each one with
        probability (rate at that time / peak rate).
        """
        P = self.P
        base = P.noise_rate * P.depth ** P.rate_exponent * (1 + P.informed_ratio) / 3600.0  # per second
        peak = base * max(P.night_factor, 2 - P.night_factor)
        horizon = max(0.0, t_end - self.t)
        n = rng.poisson(peak * horizon)
        ts = np.sort(self.t + rng.uniform(0, horizon, n))
        keep = rng.random(n) < np.array([activity(t, P.night_factor) for t in ts]) * base / peak
        # Always draw ALL the random columns (even for dropped rows) so the
        # random stream does not depend on which rows were kept.
        informed = rng.random(n) < P.informed_ratio / (1 + P.informed_ratio)
        side = rng.choice([-1, 1], n)
        usd = rng.lognormal(math.log(P.noise_usd * math.sqrt(P.depth)), 1.0, n)
        pool = P.n_noise_wallets or int(30 + 40 * P.depth ** 0.6)
        wallet = rng.integers(0, pool, n)
        inf_wallet = rng.integers(0, 3, n)
        self.bg = {"ts": ts[keep], "informed": informed[keep], "side": side[keep], "usd": usd[keep],
                   "wallet": wallet[keep], "inf_wallet": inf_wallet[keep]}
        self.bg_i = 0

    # ------------------------------------------------------------- the LP book
    @property
    def center(self) -> float:
        """LP center price as a probability."""
        return float(sigmoid(self.z_center))

    def _targets(self) -> tuple[np.ndarray, np.ndarray]:
        """Where the LPs WANT their orders: a flat ladder around the center."""
        P = self.P
        h, K, q = P.half_spread, P.lp_levels, P.level_size
        c0 = int(round(self.center * 100))
        c0 = min(max(c0, MIN_C + h), MAX_C - h)   # keep the ladder inside 1..99
        tb, ta = np.zeros(101), np.zeros(101)
        tb[max(MIN_C, c0 - h - K + 1): c0 - h + 1] = q
        ta[c0 + h: min(MAX_C, c0 + h + K - 1) + 1] = q
        return tb, ta

    def advance(self, t: float):
        """Let time pass to ``t``: LPs refill (slowly) and cancel (instantly).

        Done in chunks of at most 10 minutes so the day/night switch is
        respected during long quiet spells.
        """
        P = self.P
        while self.t < t - 1e-9:
            dt = min(t - self.t, 600.0)
            mult = activity(self.t, P.night_factor)
            # Center drifts back toward the LP belief (exponential relaxation).
            self.z_center = self.z_belief + (self.z_center - self.z_belief) * math.exp(
                -dt / (P.lp_reversion_hours * 3600))
            tb, ta = self._targets()
            keep = math.exp(-dt * mult / (P.refill_minutes * 60))   # share of the gap still missing
            # Above target -> cancel down to target at once; below -> refill gradually.
            self.bid = np.where(self.bid > tb, tb, tb - (tb - self.bid) * keep)
            self.ask = np.where(self.ask > ta, ta, ta - (ta - self.ask) * keep)
            self.t += dt
        self.t = max(self.t, t)

    # ------------------------------------------------------------ book queries
    def best_bid(self) -> int | None:
        nz = np.nonzero(self.bid[MIN_C:MAX_C + 1] > EPS)[0]
        ex = [o[1] for o in self.extra if o[0] == +1]
        cands = ([int(nz[-1]) + MIN_C] if len(nz) else []) + ex
        return max(cands) if cands else None

    def best_ask(self) -> int | None:
        nz = np.nonzero(self.ask[MIN_C:MAX_C + 1] > EPS)[0]
        ex = [o[1] for o in self.extra if o[0] == -1]
        cands = ([int(nz[0]) + MIN_C] if len(nz) else []) + ex
        return min(cands) if cands else None

    def mid(self) -> float | None:
        b, a = self.best_bid(), self.best_ask()
        if b is None or a is None:
            return None
        return (a + b) / 200.0

    def depth_usd(self, width: float = 0.05) -> float:
        """Resting dollars (price x shares) within ``width`` of the mid, both sides."""
        m = self.mid()
        if m is None:
            return 0.0
        c = np.arange(101)
        near = np.abs(c / 100.0 - m) <= width + 1e-9
        return float(((self.bid + self.ask) * c / 100.0)[near].sum())

    # -------------------------------------------------------------- execution
    def _next_ts(self) -> float:
        """Strictly increasing timestamps, so 'last trade' is never ambiguous."""
        self._last_ts = max(self.t, self._last_ts + 0.001)
        return self._last_ts

    def take(self, wallet: str, side: int, limit_c: int, max_usd: float = math.inf,
             max_shares: float = math.inf) -> tuple[float, float]:
        """A taker order that executes immediately against the book (IOC).

        side +1 = buy YES, walking UP the asks up to ``limit_c`` cents;
        side -1 = sell YES, walking DOWN the bids down to ``limit_c``.
        Stops when ``max_usd`` dollars or ``max_shares`` shares are done.
        Within a price level the LP is first in the queue (it was there
        first), then other resting orders in arrival order.
        Returns (shares traded, dollars traded).
        """
        self._order_id += 1
        oid = self._order_id
        limit_c = int(min(max(limit_c, MIN_C), MAX_C))
        levels = range(MIN_C, limit_c + 1) if side > 0 else range(MAX_C, limit_c - 1, -1)
        book = self.ask if side > 0 else self.bid
        done_sh = done_usd = 0.0
        last_price = None
        for c in levels:
            price = c / 100.0
            room = min(max_shares - done_sh, (max_usd - done_usd) / price)
            if room <= EPS:
                break
            # Makers at this level: the LP slot, then any extra resting orders.
            makers = []
            if book[c] > EPS:
                makers.append(("lp", None))
            makers += [("ex", o) for o in self.extra if o[0] == -side and o[1] == c]
            if not makers:
                continue
            level_sh = 0.0
            for kind, o in makers:
                room = min(max_shares - done_sh, (max_usd - done_usd) / price)
                if room <= EPS:
                    break
                avail = book[c] if kind == "lp" else o[3]
                q = min(avail, room)
                if q <= EPS:
                    continue
                if kind == "lp":
                    book[c] -= q
                    maker = f"lp{c % self.P.n_lp}"
                else:
                    o[3] -= q
                    maker = o[2]
                self.fills.append((self._next_ts(), price, q, side, wallet, maker, oid))
                done_sh += q
                done_usd += q * price
                level_sh += q
            if level_sh > EPS:
                # One tape row per price level touched (like a venue's trade feed).
                self.trades.append((self._last_ts, price, level_sh, side, wallet, level_sh * price))
                last_price = price
        self.extra = [o for o in self.extra if o[3] > EPS]
        if last_price is not None:
            # LPs update their center toward what just traded (they can't tell who it was).
            self.z_center += self.P.lp_learning * (float(logit(last_price)) - self.z_center)
        return done_sh, done_usd

    def post(self, wallet: str, side: int, level_c: int, shares: float) -> bool:
        """Rest a limit order (side +1 bid / -1 ask) at ``level_c`` cents.

        Refuses (returns False) if it would cross the book, i.e. execute at
        once; use ``take`` for that. Used for self-crossing (wash) trades.
        """
        b, a = self.best_bid(), self.best_ask()
        if side > 0 and a is not None and level_c >= a:
            return False
        if side < 0 and b is not None and level_c <= b:
            return False
        if not (MIN_C <= level_c <= MAX_C) or shares <= EPS:
            return False
        self.extra.append([side, int(level_c), wallet, float(shares)])
        return True

    def cancel_all(self, wallet: str):
        self.extra = [o for o in self.extra if o[2] != wallet]

    # ------------------------------------------------------ background traders
    def _background(self, i: int):
        bg, P = self.bg, self.P
        side = int(bg["side"][i])
        if bg["informed"][i]:
            # Informed trader: trade toward p_true only if the book is clearly off.
            cap = P.informed_usd * P.depth
            a, b = self.best_ask(), self.best_bid()
            w = f"inf{bg['inf_wallet'][i]}"
            if a is not None and a / 100 <= self.p_true - P.informed_edge:
                self.take(w, +1, int(math.floor((self.p_true - P.informed_edge) * 100 + 1e-9)), max_usd=cap)
            elif b is not None and b / 100 >= self.p_true + P.informed_edge:
                self.take(w, -1, int(math.ceil((self.p_true + P.informed_edge) * 100 - 1e-9)), max_usd=cap)
            return
        # Noise trader: random side and size, accepts a few cents of slippage.
        best = self.best_ask() if side > 0 else self.best_bid()
        if best is None:
            return
        limit = best + side * P.noise_slippage_c
        self.take(f"n{bg['wallet'][i]}", side, limit, max_usd=float(bg["usd"][i]))

    # -------------------------------------------------------------- main loop
    def run_until(self, t_end: float, actions=()):
        """Process background arrivals and scheduled ``actions`` up to ``t_end``.

        ``actions`` is a list of (time, function(market)). If an action and a
        background arrival have the same time, the action goes first.
        Events at or after ``t_end`` are left for a later call.
        """
        acts = sorted(actions, key=lambda a: a[0])
        ai, ts = 0, self.bg["ts"]
        while True:
            t_bg = ts[self.bg_i] if self.bg_i < len(ts) else math.inf
            t_act = acts[ai][0] if ai < len(acts) else math.inf
            t = min(t_bg, t_act)
            if t >= t_end:
                break
            self.advance(t)
            if t_act <= t_bg:
                acts[ai][1](self)
                ai += 1
            else:
                self._background(self.bg_i)
                self.bg_i += 1
        self.advance(t_end)

    # ---------------------------------------------------------------- outputs
    def trades_df(self) -> pd.DataFrame:
        cols = ["ts", "price", "size", "side", "wallet", "usd"]
        return pd.DataFrame(self.trades, columns=cols)

    def fills_df(self) -> pd.DataFrame:
        cols = ["ts", "price", "size", "side", "taker", "maker", "order_id"]
        return pd.DataFrame(self.fills, columns=cols)

    def last_price(self, before: float | None = None) -> float:
        """Displayed price = last trade (strictly before ``before`` if given)."""
        for row in reversed(self.trades):
            if before is None or row[0] < before:
                return row[1]
        return float("nan")
