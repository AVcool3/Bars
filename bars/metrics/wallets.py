"""Who is trading: concentration and fake-volume ("wash-like") measures.

Polymarket's public trade feed gives the wallet of the *taker* of each fill
(not the counterparty), so two measures are possible from it:

* ``top_k_share``: share of dollar volume from the k biggest wallets.
* ``washlike_share``: share of volume that is a wallet trading against its
  own earlier position, i.e. buying and selling the same market inside the
  window ("round trips"). Real traders do this too, so it is a heuristic.

``wash_rings`` implements the network idea of the Columbia study (Sirolly,
Ma, Kanoria & Sethi): when both sides of each fill are known (on-chain data,
or the simulator), find groups of wallets that trade almost only with each
other. It is used by the attack simulator now and on-chain data later.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd


def _usd(trades: pd.DataFrame) -> pd.Series:
    return trades["usd"] if "usd" in trades else trades["price"] * trades["size"]


def top_k_share(trades: pd.DataFrame, k: int = 5) -> float:
    """Share of dollar volume from the k largest wallets (NaN if no wallets)."""
    if trades.empty or "wallet" not in trades or trades["wallet"].isna().all():
        return float("nan")
    v = _usd(trades).groupby(trades["wallet"]).sum().sort_values(ascending=False)
    tot = v.sum()
    return float(v.head(k).sum() / tot) if tot > 0 else float("nan")


def unique_wallets(trades: pd.DataFrame) -> float:
    if trades.empty or "wallet" not in trades:
        return float("nan")
    return float(trades["wallet"].nunique())


def washlike_share(trades: pd.DataFrame) -> float:
    """Share of traded shares that are same-wallet round trips.

    For each wallet: bought = YES shares bought, sold = YES shares sold.
    A wallet that buys 100 and sells 90 has 2 × 90 = 180 shares of
    round-trip volume. The result is total round-trip shares / total shares.
    0 = nobody both bought and sold; 1 = every share was undone by the same wallet.
    """
    if trades.empty or "wallet" not in trades or trades["wallet"].isna().all():
        return float("nan")
    t = trades.assign(bought=np.where(trades["side"] > 0, trades["size"], 0.0),
                      sold=np.where(trades["side"] < 0, trades["size"], 0.0))
    g = t.groupby("wallet")[["bought", "sold"]].sum()
    total = (g["bought"] + g["sold"]).sum()
    if total <= 0:
        return float("nan")
    return float((2 * np.minimum(g["bought"], g["sold"])).sum() / total)


def wash_rings(fills: pd.DataFrame, min_internal_share: float = 0.9, min_volume: float = 0.0) -> list[dict]:
    """Groups of wallets that trade (almost) only with each other.

    ``fills`` needs columns maker, taker, size. We build a graph with an edge
    between every maker and taker, take its connected components after
    removing edges to "hub" wallets (wallets that trade with many different
    counterparties, like real market makers), and flag components whose
    volume is at least ``min_internal_share`` internal.

    Returns a list of {"wallets": [...], "volume": v, "internal_share": s}.
    This is a simplified version of the Columbia method, enough to catch the
    closed rings the simulator plants; see the module docstring.
    """
    if fills.empty:
        return []
    vol_by_wallet = defaultdict(float)
    partners = defaultdict(set)
    for m, t, s in fills[["maker", "taker", "size"]].itertuples(index=False):
        vol_by_wallet[m] += s
        vol_by_wallet[t] += s
        partners[m].add(t)
        partners[t].add(m)
    # Hubs (real market makers), by either rule:
    # 1. far more partners than almost everyone else (top 5% by partner count), or
    # 2. at least 5 partners, half or more of whom traded with nobody else.
    #    A market maker serves many one-off customers; a wash ring's members
    #    trade with each other again and again. Rule 2 fixes a false alarm
    #    found by the attack-lab agent: with 3 market makers among 33 wallets,
    #    rule 1 missed them and each maker + its customers looked like a ring.
    deg = np.array([len(v) for v in partners.values()])
    hub_cut = max(5, int(np.percentile(deg, 95)) + 1)
    hubs = {w for w, p in partners.items() if len(p) >= hub_cut}
    hubs |= {w for w, p in partners.items()
             if len(p) >= 5 and np.mean([len(partners[q]) == 1 for q in p]) >= 0.5}

    # Union-find over non-hub edges.
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for m, t in fills[["maker", "taker"]].itertuples(index=False):
        if m in hubs or t in hubs or m == t:
            find(m), find(t)
            continue
        ra, rb = find(m), find(t)
        if ra != rb:
            parent[ra] = rb
    comp = defaultdict(set)
    for w in vol_by_wallet:
        comp[find(w)].add(w)

    rings = []
    for members in comp.values():
        if len(members) < 2:
            continue
        inside = fills[fills["maker"].isin(members) & fills["taker"].isin(members)]["size"].sum()
        touching = fills[fills["maker"].isin(members) | fills["taker"].isin(members)]["size"].sum()
        share = inside / touching if touching > 0 else 0.0
        if share >= min_internal_share and inside >= min_volume:
            rings.append({"wallets": sorted(members), "volume": float(inside), "internal_share": float(share)})
    return sorted(rings, key=lambda r: -r["volume"])
