"""Overnight recorder: the same political questions priced on Kalshi and Polymarket.

Every ``--every`` minutes, for each event in bars/sources/event_map.py:
  * fetch both venues' open markets
  * pair candidates by name
  * save best bid / best ask / last on each side (+ Polymarket book depth
    within 5 cents for the top candidates)

Raw snapshots go to data/recordings/cross_venue.jsonl (git-ignored: venue
data stays local, see docs/DATA_POLICY.md). ``--summarize`` writes only
aggregate statistics to reports/CROSS_VENUE.md and reports/cross_venue.json:
how far apart the venues are, how often the gap exceeds both spreads (a real
disagreement, not just a wide quote), and whether gaps close over time.

Usage:
    python scripts/record_cross_venue.py --every 15 --hours 8     # record
    python scripts/record_cross_venue.py --summarize              # report
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars.data import polymarket as pm                      # noqa: E402
from bars.data.kalshi import RestClient                     # noqa: E402
from bars.sources import event_map as EM                    # noqa: E402
from bars import jsonsafe                                    # noqa: E402

OUT = Path("data/recordings/cross_venue.jsonl")
TOP_BOOKS = 5          # book depth for the 5 most-likely candidates per event


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def depth_within(book: dict | None, mid: float, cents: float = 0.05) -> float | None:
    """Dollars resting within ``cents`` of the mid on both sides of a Polymarket book."""
    if not book or mid is None:
        return None
    tot = 0.0
    for side in ("bids", "asks"):
        for lvl in book.get(side, []):
            p, s = f(lvl.get("price")), f(lvl.get("size"))
            if p is not None and s is not None and abs(p - mid) <= cents:
                tot += p * s
    return tot


def snapshot(client: RestClient) -> list[dict]:
    now = time.time()
    rows = []
    for ev in EM.EVENTS:
        km = (client.get("/markets", {"event_ticker": ev["kalshi_event"], "status": "open", "limit": 1000})
              or {}).get("markets", [])
        pe = pm.get_json(f"{pm.GAMMA}/events", {"slug": ev["polymarket_event"]}) or []
        pms = [m for m in (pe[0].get("markets", []) if pe else []) if not m.get("closed")]
        pairs = EM.pair_outcomes(km, pms, ev)
        pairs.sort(key=lambda kp: -(f(kp[1].get("lastTradePrice")) or 0))
        for i, (k, p) in enumerate(pairs):
            r = {"ts": now, "event": ev["id"], "candidate": EM.outcome_key(ev, k, "kalshi"), "category": ev["category"],
                 "k_bid": f(k.get("yes_bid_dollars")), "k_ask": f(k.get("yes_ask_dollars")),
                 "k_last": f(k.get("last_price_dollars")), "k_vol24": f(k.get("volume_24h_fp")),
                 "p_bid": f(p.get("bestBid")), "p_ask": f(p.get("bestAsk")),
                 "p_last": f(p.get("lastTradePrice")), "p_vol24": f(p.get("volume24hr"))}
            if i < TOP_BOOKS:
                try:
                    tok = json.loads(p.get("clobTokenIds") or "[]")
                    mid = (r["p_bid"] + r["p_ask"]) / 2 if r["p_bid"] and r["p_ask"] else None
                    r["p_depth5c"] = depth_within(pm.book(tok[0]) if tok else None, mid)
                except Exception:
                    r["p_depth5c"] = None
            rows.append(r)
    return rows


def record(every_min: float, hours: float):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    client = RestClient()
    end = time.time() + hours * 3600
    while time.time() < end:
        t0 = time.time()
        try:
            rows = snapshot(client)
            with OUT.open("a") as fh:
                for r in rows:
                    fh.write(json.dumps(r) + "\n")
            print(f"{pd.Timestamp.now(tz='UTC'):%H:%M} saved {len(rows)} pairs", flush=True)
        except Exception as e:      # keep recording through transient venue errors
            print(f"snapshot failed: {e}", flush=True)
        time.sleep(max(0.0, every_min * 60 - (time.time() - t0)))


def summarize(path: Path = OUT, reports: Path = Path("reports")) -> dict:
    df = pd.read_json(path, lines=True)
    two_sided = lambda b, a: (b > 0) & (a > b) & (a < 1)
    df = df[two_sided(df.k_bid, df.k_ask) & two_sided(df.p_bid, df.p_ask)].copy()
    df["k_mid"], df["p_mid"] = (df.k_bid + df.k_ask) / 2, (df.p_bid + df.p_ask) / 2
    df["gap"] = df.k_mid - df.p_mid
    # A "real" disagreement: one venue's bid is above the other's ask, so the
    # gap cannot be explained by either venue's own spread.
    df["crossed"] = (df.k_bid > df.p_ask) | (df.p_bid > df.k_ask)
    # Crossing by a cent is inside Kalshi's trading fee (up to ~1.75c per contract
    # near 50%), so it is not money on the table. Count crossings wider than 2c separately.
    df["cross_size"] = np.maximum(df.k_bid - df.p_ask, df.p_bid - df.k_ask)
    df["crossed_2c"] = df.cross_size > 0.02
    df["k_spread"], df["p_spread"] = df.k_ask - df.k_bid, df.p_ask - df.p_bid
    # rows recorded before macro events were added have no category: they are all politics
    df["category"] = df["category"].fillna("politics") if "category" in df else "politics"
    df["band"] = pd.cut(df[["k_mid", "p_mid"]].mean(axis=1), [0, 0.02, 0.1, 0.3, 1.0],
                        labels=["<2%", "2-10%", "10-30%", ">30%"])
    by_band = (df.groupby("band", observed=True)
                 .agg(n=("gap", "size"), mean_abs_gap=("gap", lambda g: g.abs().mean()),
                      p90_abs_gap=("gap", lambda g: g.abs().quantile(0.9)),
                      crossed_share=("crossed", "mean"), crossed_2c_share=("crossed_2c", "mean"),
                      k_spread=("k_spread", "median"), p_spread=("p_spread", "median"))
                 .reset_index())
    # Persistence: does a candidate's gap at one snapshot predict the next one?
    df = df.sort_values(["event", "candidate", "ts"])
    df["gap_next"] = df.groupby(["event", "candidate"]).gap.shift(-1)
    pers = df.dropna(subset=["gap_next"])
    persistence = float(np.corrcoef(pers.gap, pers.gap_next)[0, 1]) if len(pers) > 10 else None
    by_cat = (df.groupby("category").agg(n=("gap", "size"), mean_abs_gap=("gap", lambda g: g.abs().mean()),
                                         crossed_share=("crossed", "mean"),
                                         crossed_2c_share=("crossed_2c", "mean")).reset_index())
    out = {
        "by_category": json.loads(by_cat.to_json(orient="records")),
        "snapshots": int(df.ts.nunique()), "pairs": int(df.groupby(["event", "candidate"]).ngroups),
        "hours": round((df.ts.max() - df.ts.min()) / 3600, 2) if len(df) else 0,
        "mean_abs_gap": float(df.gap.abs().mean()) if len(df) else None,
        "crossed_share": float(df.crossed.mean()) if len(df) else None,
        "crossed_2c_share": float(df.crossed_2c.mean()) if len(df) else None,
        "gap_persistence_corr": persistence,
        "by_price_band": json.loads(by_band.to_json(orient="records")),
        "notes": ["Gap = Kalshi mid - Polymarket mid for the same candidate at the same moment.",
                  "Crossed = one venue's bid above the other's ask (a disagreement neither spread explains).",
                  "Crossed > 2c = crossed by more than Kalshi's fee, i.e. after costs.",
                  "Aggregates only; raw snapshots stay in data/recordings (git-ignored)."],
    }
    reports.mkdir(exist_ok=True)
    (reports / "cross_venue.json").write_text(jsonsafe.dumps(out, indent=2))
    lines = ["# Cross-venue disagreement: Kalshi vs Polymarket, same political questions", "",
             f"{out['snapshots']} snapshots over {out['hours']} h, {out['pairs']} candidate pairs "
             f"(politics: 2028 winner and both nominations; macro: Jan and Mar 2027 FOMC decisions).", "",
             f"* Mean absolute gap between venues: **{out['mean_abs_gap']:.4f}** (probability points / 100)"
             if out["mean_abs_gap"] is not None else "* no two-sided pairs yet",
             f"* Share of snapshots where the venues' quotes **cross** (bid on one > ask on the other): "
             f"**{out['crossed_share']:.1%}**; by more than 2¢ (beyond fees): **{out['crossed_2c_share']:.1%}**"
             if out["crossed_share"] is not None else "",
             f"* Gap persistence (corr. of gap with next snapshot's gap): {persistence:.2f}"
             if persistence is not None else "", "",
             "| Price band | n | mean abs gap | 90th pct gap | crossed | Kalshi spread | Polymarket spread |",
             "|---|---|---|---|---|---|---|"]
    for r in out["by_price_band"]:
        lines.append(f"| {r['band']} | {r['n']} | {r['mean_abs_gap']:.4f} | {r['p90_abs_gap']:.4f} | "
                     f"{r['crossed_share']:.1%} | {r['k_spread']:.3f} | {r['p_spread']:.3f} |")
    lines += ["", "| Category | n | mean abs gap | crossed | crossed > 2¢ |", "|---|---|---|---|---|"]
    lines += [f"| {r['category']} | {r['n']} | {r['mean_abs_gap']:.4f} | {r['crossed_share']:.1%} | "
              f"{r['crossed_2c_share']:.1%} |"
              for r in out["by_category"]]
    lines += ["", *[f"* {n}" for n in out["notes"]]]
    (reports / "CROSS_VENUE.md").write_text("\n".join(lines) + "\n")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=float, default=15)
    ap.add_argument("--hours", type=float, default=8)
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args()
    if a.summarize:
        print(json.dumps(summarize(), indent=2))
    else:
        record(a.every, a.hours)
