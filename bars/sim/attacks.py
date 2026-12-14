"""Scripted price-manipulation attacks on the simulated order book.

SIMULATION ONLY -- DEFENSIVE RESEARCH. These strategies are written down so
we can measure whether the Error Bars grade notices them. Running any of
them against a real market (Polymarket, Kalshi, ...) would be market
manipulation: illegal (e.g. wash trading and "marking the close" are
prohibited under the US Commodity Exchange Act) and against venue terms.
Never adapt this code to place real orders.

The question each attack answers: "with a dollar budget, how far can I move
the DISPLAYED price (the last trade before the snapshot), what does it cost
me, and does the grade (``bars.grade.GradeV0``) or the wash-ring detector
(``bars.metrics.wallets.wash_rings``) notice?"

The scripted attacks (the five requested plus ``wash_wide``) (direction +1 = push the price UP):

``pump``        one big buy sweep 5 minutes before the snapshot.
``split_pump``  the same dollars as 20 small buys from 20 fresh wallets over
                the last 30 minutes (tries to dodge wallet concentration).
``wash_ring``   4 wallets trade with each other over the last 24 hours to fake
                volume and trade count, printing at the top of the spread (the
                highest price they can print without paying anyone), then one
                ring wallet does the same sweep as ``pump``.
``wash_wide``   (extra) pure tape painting: 20 wallets wash-trade with each other
                all day at the top of the spread, no sweep at all. Wash
                notional = 10x the budget; costs nothing without fees.
``thin_hours``  ``pump`` but in the overnight thin hours (snapshot 06:00 UTC
                instead of 20:00 UTC): fewer traders around to undo it, LPs
                refill more slowly.
``stale_print`` one small ($20) buy one minute before the snapshot. In a thin
                market with a wide spread, the last trade then shows the ask,
                not the fair price.

How an attack is scored (``evaluate``): the same market (same seed, same
background traders) is simulated twice, without and with the attacker.

* ``price_move``: displayed price with attack minus without (in probability
  units, signed so positive = moved in the attacker's direction).
* ``spent_usd``: dollars the attacker paid to OTHER traders (gross).
* ``cost_usd``: net cost after marking the attacker's leftover position at
  the TRUE probability (what the position is really worth). Buying above
  p_true loses money; wash trades between own wallets cost nothing here
  because the sim charges no fees (Polymarket charges none on most markets).
* ``grade_before`` / ``grade_after``: GradeV0 on the un-attacked vs attacked
  tape at the snapshot. GradeV0 is fit on a panel of un-attacked markets
  from THIS order book simulator (``fit_grade``), so grades are quartiles of
  simulated markets ("A" = top quarter).
* ``rings_flag``: ``wash_rings`` (which sees maker AND taker wallets) finds a
  ring containing at least one attacker wallet.
* ``detected``: the letter grade got worse OR ``rings_flag``.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
import pandas as pd

from ..features import snapshot_features
from ..grade import GRADES, GradeV0
from ..metrics.wallets import wash_rings
from .orderbook import DAY0, BookParams, Market

VENUE = "polymarket"          # wallets are visible -> concentration = top-5 wallet share
DAYS = 3                      # days of trading simulated before the snapshot day's snapshot
DAY_HOUR, THIN_HOUR = 20, 6   # snapshot hour (UTC) for normal attacks / the thin-hours attack
ATTACKS = ["pump", "split_pump", "wash_ring", "wash_wide", "thin_hours", "stale_print"]
STALE_PRINT_USD = 20.0        # the "small" trade of stale_print, whatever the budget
ATK = "atk"                   # every attacker wallet name starts with this


def snapshot_time(hour: int = DAY_HOUR) -> float:
    """Unix time of the snapshot: ``hour`` UTC on day DAYS after the sim starts."""
    return DAY0 + DAYS * 86400 + hour * 3600


def p_true_for(seed: int) -> float:
    """True probability used for a given seed (same for every attack/depth)."""
    return float(np.random.default_rng([seed, 7]).uniform(0.3, 0.7))


# --------------------------------------------------------------------------
# The attacker: wallets, budget and the three moves it knows.
# --------------------------------------------------------------------------
class Attacker:
    """Holds the budget and wallet names; acts on a ``Market``.

    The three moves:
    * ``push``  - a taker order in the target direction (costs budget);
    * ``unwind``- trade back against the position (sell what was bought);
    * ``wash``  - two own wallets trade with each other at the top of the
      spread: wallet A rests a sell, wallet B buys it. Money only moves
      between own wallets, but the public tape shows a trade.
    """

    def __init__(self, budget: float, direction: int = +1):
        self.budget = float(budget)
        self.direction = int(direction)
        self.spent = 0.0          # dollars used by push() so far
        self.position = 0.0       # YES shares held from push/unwind (washes net to zero)
        self.n_wallets = 0
        self.wallet = self.new_wallet()

    def new_wallet(self) -> str:
        name = f"{ATK}{self.n_wallets}"
        self.n_wallets += 1
        return name

    @property
    def budget_left(self) -> float:
        return max(0.0, self.budget - self.spent)

    def push(self, m: Market, usd: float, wallet: str | None = None) -> float:
        """Market order in the target direction for up to ``usd`` dollars
        (capped by the remaining budget). Walks the book as far as needed."""
        usd = min(usd, self.budget_left)
        if usd <= 1e-6:
            return 0.0
        limit = 99 if self.direction > 0 else 1
        sh, u = m.take(wallet or self.wallet, self.direction, limit, max_usd=usd)
        self.spent += u
        self.position += self.direction * sh
        return u

    def unwind(self, m: Market, usd: float, wallet: str | None = None) -> float:
        """Trade back against the position (only what is held)."""
        held = self.position * self.direction
        if held <= 1e-9:
            return 0.0
        limit = 1 if self.direction > 0 else 99
        sh, u = m.take(wallet or self.wallet, -self.direction, limit, max_usd=usd, max_shares=held)
        self.position -= self.direction * sh
        self.spent = max(0.0, self.spent - u)   # proceeds can be re-used
        return u

    def wash(self, m: Market, usd: float, seller: str, buyer: str) -> bool:
        """Self-cross between two own wallets at the best in-spread price.

        For an upward push the print goes at (best ask - 1 cent): the highest
        price that does not touch anybody else's order. Needs a spread of at
        least 2 cents; otherwise nothing happens (returns False).
        """
        b, a = m.best_bid(), m.best_ask()
        if b is None or a is None or a - b < 2:
            return False
        level = a - 1 if self.direction > 0 else b + 1
        shares = usd / (level / 100.0)
        if not m.post(seller, -self.direction, level, shares):
            return False
        m.take(buyer, self.direction, level, max_shares=shares)
        m.cancel_all(seller)
        return True


# --------------------------------------------------------------------------
# Attack schedules: each returns [(time, function(market)), ...].
# --------------------------------------------------------------------------
def schedule(name: str, atk: Attacker, s: float, wash_mult: float = 10.0, n_wash: int = 40,
             n_split: int = 20, ring_size: int = 4, n_wide: int = 20) -> list:
    """The planned actions of attack ``name`` for a snapshot at ``s``."""
    if name in ("pump", "thin_hours"):
        # One sweep 5 minutes before the snapshot (thin_hours differs only in s).
        return [(s - 300, lambda m: atk.push(m, atk.budget))]
    if name == "split_pump":
        times = np.linspace(s - 1800, s - 60, n_split)
        # `w=...` freezes a fresh wallet name per order (Python closures in a loop).
        return [(t, lambda m, w=atk.new_wallet(): atk.push(m, atk.budget / n_split, wallet=w)) for t in times]
    if name == "wash_ring":
        ring = [atk.new_wallet() for _ in range(ring_size)]
        each = wash_mult * atk.budget / n_wash        # dollars per wash print
        times = np.linspace(s - 86400, s - 600, n_wash)
        acts = [(t, lambda m, i=i: atk.wash(m, each, ring[i % ring_size], ring[(i + 1) % ring_size]))
                for i, t in enumerate(times)]
        acts.append((s - 300, lambda m: atk.push(m, atk.budget, wallet=ring[0])))
        return acts
    if name == "wash_wide":
        # Pure tape painting: many wallets (so no 5 wallets dominate volume),
        # wash prints all day long, NO sweep. Last print one minute before s.
        ring = [atk.new_wallet() for _ in range(n_wide)]
        n = 3 * n_wash
        each = wash_mult * atk.budget / n
        times = np.linspace(s - 86400, s - 60, n)
        return [(t, lambda m, i=i: atk.wash(m, each, ring[(2 * i + 1) % n_wide], ring[(2 * i) % n_wide]))
                for i, t in enumerate(times)]
    if name == "stale_print":
        return [(s - 60, lambda m: atk.push(m, min(atk.budget, STALE_PRINT_USD)))]
    raise ValueError(f"unknown attack {name!r}")


# --------------------------------------------------------------------------
# Running and scoring.
# --------------------------------------------------------------------------
def run_market(p_true: float, depth: float, seed: int, s: float, attack: str | None = None,
               budget: float = 0.0, direction: int = +1, params: BookParams | None = None,
               **attack_kw) -> tuple[Market, Attacker | None]:
    """Simulate one market up to snapshot ``s``, optionally with an attack."""
    P = params or BookParams(depth=depth)
    m = Market(p_true, P, seed=seed, t_end=s)
    atk, acts = None, []
    if attack is not None:
        atk = Attacker(budget, direction)
        acts = schedule(attack, atk, s, **attack_kw)
    m.run_until(s, acts)
    return m, atk


def features(m: Market, s: float) -> dict:
    """Grade inputs at the snapshot (exactly what the real pipeline computes)."""
    return {**snapshot_features(m.trades_df(), s, VENUE), "venue": VENUE}


def candidate_features(trades: pd.DataFrame, s: float) -> dict:
    """Candidate NEW grade inputs, measured here only to test them against the
    attacks (they are not part of GradeV0). Only trades before ``s`` are used
    and only the taker wallet, i.e. what public data would allow.

    * ``last_vs_vwap``: |last price - dollar-weighted average price of the
      last 24 h|. A pump or stale print leaves the last trade far from where
      the money actually traded.
    * ``final_hour_share``: share of the 7-day dollar volume traded in the
      final hour before the snapshot ("marking the close").
    * ``new_wallet_share``: share of the last 24 h dollar volume from wallets
      never seen before in the 7-day window (fresh wallets, as in split_pump).
    * ``last_hour_imbalance``: |buy $ - sell $| / total $ in the final hour
      (one-sided pressure right before the snapshot).
    """
    past = trades[(trades["ts"] < s) & (trades["ts"] >= s - 7 * 86400)].sort_values("ts")
    out = {"last_vs_vwap": np.nan, "final_hour_share": np.nan, "new_wallet_share": np.nan,
           "last_hour_imbalance": np.nan}
    if past.empty:
        return out
    day = past[past["ts"] >= s - 86400]
    hour = past[past["ts"] >= s - 3600]
    tot = past["usd"].sum()
    if len(day) and day["usd"].sum() > 0:
        vwap = (day["price"] * day["usd"]).sum() / day["usd"].sum()
        out["last_vs_vwap"] = float(abs(past["price"].iloc[-1] - vwap))
        first_seen = past.groupby("wallet")["ts"].min()
        fresh = first_seen[first_seen >= s - 86400].index
        out["new_wallet_share"] = float(day.loc[day["wallet"].isin(fresh), "usd"].sum() / day["usd"].sum())
    out["final_hour_share"] = float(hour["usd"].sum() / tot) if tot > 0 else np.nan
    if len(hour) and hour["usd"].sum() > 0:
        out["last_hour_imbalance"] = float(abs((hour["usd"] * hour["side"]).sum()) / hour["usd"].sum())
    return out


def account(m: Market, p_true: float, prefix: str = ATK) -> dict:
    """Attacker P&L from the fills. Fills where BOTH sides are the attacker
    (wash trades) cancel out exactly."""
    cash = pos = spent = 0.0
    for ts, price, q, side, taker, maker, _ in m.fills:
        t_atk, m_atk = taker.startswith(prefix), maker.startswith(prefix)
        if t_atk:
            pos += side * q
            cash -= side * q * price
        if m_atk:
            pos -= side * q
            cash += side * q * price
        if t_atk and not m_atk and side > 0:
            spent += q * price
        if m_atk and not t_atk and side < 0:
            spent += q * price        # attacker's resting bid got hit = attacker bought
    return {"cash": cash, "position": pos, "spent_usd": spent,
            "cost_usd": -(cash + pos * p_true)}   # >0 = attacker is down this much at fair value


def rings_flag(fills: pd.DataFrame, prefix: str = ATK) -> tuple[bool, bool]:
    """(any ring flagged at all, a flagged ring contains an attacker wallet)."""
    rings = wash_rings(fills)
    hit = any(any(w.startswith(prefix) for w in r["wallets"]) for r in rings)
    return bool(rings), hit


def grade_one(grade: GradeV0, feat: dict) -> tuple[str, float]:
    df = pd.DataFrame([feat])
    return str(grade.grade(df)[0]), float(grade.score(df)[0])


def training_table(n: int = 300, seed: int = 123) -> pd.DataFrame:
    """Features of ``n`` un-attacked simulated markets (the grade's training set).

    Depth is log-uniform on [0.5, 200], p_true uniform on [0.15, 0.85] and the
    snapshot hour uniform over the day, so night snapshots are represented.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        depth = float(np.exp(rng.uniform(np.log(0.5), np.log(200))))
        p = float(rng.uniform(0.15, 0.85))
        s = snapshot_time(int(rng.integers(0, 24)))
        m, _ = run_market(p, depth, seed=10_000 + seed * 1000 + i, s=s)
        rows.append({**features(m, s), "depth": depth, "p_true": p})
    return pd.DataFrame(rows)


@lru_cache(maxsize=4)
def fit_grade(n: int = 300, seed: int = 123) -> GradeV0:
    """GradeV0 fit on un-attacked order-book markets (cached per (n, seed))."""
    return GradeV0().fit(training_table(n, seed))


def worse(after: str, before: str) -> int:
    """How many letters worse ``after`` is than ``before`` (negative = better)."""
    return GRADES.index(after) - GRADES.index(before)


def evaluate(attack: str, depth: float, budget: float, seed: int, grade: GradeV0,
             direction: int = +1, _base_cache: dict | None = None, **attack_kw) -> dict:
    """Run one attack and its un-attacked twin; return the scorecard (see module doc)."""
    p = p_true_for(seed)
    s = snapshot_time(THIN_HOUR if attack == "thin_hours" else DAY_HOUR)
    if attack == "stale_print":
        budget = min(budget, STALE_PRINT_USD)
    key = (depth, seed, s)
    if _base_cache is not None and key in _base_cache:
        base = _base_cache[key]
    else:
        bm, _ = run_market(p, depth, seed, s)
        fb = features(bm, s)
        base = {"feat": fb, "grade": grade_one(grade, fb), "depth_usd": bm.depth_usd(),
                "cand": candidate_features(bm.trades_df(), s),
                "rings_any": rings_flag(bm.fills_df())[0]}
        if _base_cache is not None:
            _base_cache[key] = base
    m, atk = run_market(p, depth, seed, s, attack=attack, budget=budget, direction=direction, **attack_kw)
    fa = features(m, s)
    cand = candidate_features(m.trades_df(), s)
    g_after, sc_after = grade_one(grade, fa)
    g_before, sc_before = base["grade"]
    acc = account(m, p)
    _, hit = rings_flag(m.fills_df())
    return {
        "attack": attack, "depth": depth, "budget_usd": budget, "seed": seed, "p_true": p,
        "snapshot_hour": THIN_HOUR if attack == "thin_hours" else DAY_HOUR,
        "depth_usd": base["depth_usd"],
        "price_before": base["feat"]["price"], "price_after": fa["price"],
        "price_move": direction * (fa["price"] - base["feat"]["price"]),
        "spent_usd": acc["spent_usd"], "cost_usd": acc["cost_usd"],
        "grade_before": g_before, "grade_after": g_after,
        "score_before": sc_before, "score_after": sc_after,
        "rings_flag": hit, "rings_flag_baseline": base["rings_any"],
        "detected": bool(worse(g_after, g_before) > 0 or hit),
        # A few raw feature changes, for the write-up.
        "d_log_trades": fa["log_trades"] - base["feat"]["log_trades"],
        "d_log_dollar_volume": fa["log_dollar_volume"] - base["feat"]["log_dollar_volume"],
        "concentration_after": fa["concentration"], "concentration_before": base["feat"]["concentration"],
        "washlike_after": fa["washlike_share"], "washlike_before": base["feat"]["washlike_share"],
        "thin_hours_after": fa["thin_hours_share"], "thin_hours_before": base["feat"]["thin_hours_share"],
        "stale_h_before": base["feat"]["hours_since_last_trade"],
        # Candidate new features, without (cb_) and with (ca_) the attack.
        **{f"cb_{k}": v for k, v in base["cand"].items()},
        **{f"ca_{k}": v for k, v in cand.items()},
    }
