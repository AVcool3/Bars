"""Study 2, stage 3: prices and cut-offs, with NO outcomes (docs/PREREG_CROSSVENUE.md).

For each matched outcome pair (bars/sources/resolved_outcome_pairs.csv):
  1. schedule: each venue's SCHEDULED close and actual stop time. Venue
     responses also carry results and final prices; only the four time
     fields are kept (allowlist), so the outcome is never stored here.
  2. anchor = earlier scheduled close; snapshot s = anchor - 24 h.
  3. trades from s - 7 days to s + 12 h on both venues (git-ignored files).
  4. the pairs table: price at s, price at s + 12 h (for H6), trade counts and
     dollar volume in the 7-day look-back, hours since each venue's last
     trade (for the staleness sensitivity check), closed_early. No y column.
  5. filters (grade_xv.eligible_pairs), disagreement, quartile cut-offs ->
     models/grade_xv1.json + reports/xv_stage3.json (letter counts).

Usage:
  .venv/bin/python scripts/xv_stage3.py download   # steps 1-3, resumable
  .venv/bin/python scripts/xv_stage3.py build      # steps 4-5
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bars import grade_xv as XV  # noqa: E402
from bars.data import kalshi_history as kh  # noqa: E402
from bars.data import polymarket as pm  # noqa: E402
from bars.data.kalshi import RestClient, iso_to_ms  # noqa: E402
from bars.features import LOOKBACK_DAYS, price_at  # noqa: E402

OUT = ROOT / "data/xv/stage3"
PAIRS = ROOT / "bars/sources/resolved_outcome_pairs.csv"
HORIZON_H = 24          # snapshot = anchor - 24 h (same as Phase 0)
NEXT_H = XV.NEXT_H      # H6 looks 12 h past the snapshot


def _iso(x):
    return iso_to_ms(x) / 1000.0 if isinstance(x, str) and x else float("nan")


# ---------------------------------------------------------------------------
# 1. Schedules (time fields only)
# ---------------------------------------------------------------------------
def kalshi_schedule(c: RestClient, ticker: str) -> dict:
    for path in (f"/markets/{ticker}", f"/historical/markets/{ticker}"):
        try:
            d = c.get(path)          # a 404 raises; try the historical endpoint next
        except Exception:
            d = None
        if d and d.get("market"):
            m = d["market"]
            return {"scheduled": _iso(m.get("expected_expiration_time")), "stopped": _iso(m.get("close_time"))}
    return {"scheduled": float("nan"), "stopped": float("nan")}


def poly_schedule(cid: str) -> dict:
    m = pm.get_json(f"{pm.GAMMA}/markets", {"condition_ids": cid, "closed": "true"}) or []
    m = m[0] if m else {}
    return {"scheduled": pm.parse_time(m.get("endDate")) or float("nan"),
            "stopped": pm.parse_time(m.get("closedTime")) or float("nan"),
            "first_outcome_is_yes": _first_is_yes(m.get("outcomes"))}


def _first_is_yes(o):
    if isinstance(o, str):
        try:
            o = json.loads(o)
        except ValueError:
            return False
    return bool(o) and o[0] == "Yes"


def download() -> None:
    pairs = pd.read_csv(PAIRS)
    OUT.mkdir(parents=True, exist_ok=True)
    sched_f = OUT / "schedule.json"
    sched = json.loads(sched_f.read_text()) if sched_f.exists() else {}
    c = RestClient()
    todo_k = [t for t in pairs.kalshi_ticker.unique() if f"k:{t}" not in sched]
    todo_p = [t for t in pairs.polymarket_condition_id.unique() if f"p:{t}" not in sched]
    with ThreadPoolExecutor(8) as ex:
        for t, r in zip(todo_k, ex.map(lambda t: kalshi_schedule(RestClient(), t), todo_k)):
            sched[f"k:{t}"] = r
        for t, r in zip(todo_p, ex.map(poly_schedule, todo_p)):
            sched[f"p:{t}"] = r
    sched_f.write_text(json.dumps(sched))
    print(f"schedules: {len(sched)}", flush=True)

    cut = kh.cutoffs(c)["trades_created_ts"]
    (OUT / "trades/kalshi").mkdir(parents=True, exist_ok=True)
    (OUT / "trades/polymarket").mkdir(parents=True, exist_ok=True)
    jobs = []
    for _, r in pairs.iterrows():
        k, p = sched[f"k:{r.kalshi_ticker}"], sched[f"p:{r.polymarket_condition_id}"]
        anchor = np.nanmin([k["scheduled"], p["scheduled"]])
        if not np.isfinite(anchor):
            continue
        s = anchor - HORIZON_H * 3600
        jobs.append((r.kalshi_ticker, r.polymarket_condition_id, s))

    def one(job):
        kt, cid, s = job
        a, b = int(s - LOOKBACK_DAYS * 86400), int(s + NEXT_H * 3600)
        fk = OUT / "trades/kalshi" / f"{kt}.csv.gz"
        fp = OUT / "trades/polymarket" / f"{cid}.csv.gz"
        if not fk.exists():
            kh.fetch_trades(RestClient(), kt, a, b, cut).to_csv(fk, index=False)
        if not fp.exists():
            df = pm.fetch_trades(cid, a, max_pages=400)
            if not df.attrs.get("complete", True):
                with open(OUT / "incomplete.txt", "a") as fh:
                    fh.write(cid + "\n")
            df[df.ts <= b].to_csv(fp, index=False)
        return 1

    with ThreadPoolExecutor(8) as ex:
        for i, _ in enumerate(ex.map(one, jobs), 1):
            if i % 50 == 0:
                print(f"  trades {i}/{len(jobs)}", flush=True)
    print("STAGE3_DOWNLOAD_DONE", flush=True)


# ---------------------------------------------------------------------------
# 4-5. Pairs table (no outcomes), filters, cut-offs
# ---------------------------------------------------------------------------
def _window(tr: pd.DataFrame, s: float) -> pd.DataFrame:
    return tr[(tr.ts < s) & (tr.ts >= s - LOOKBACK_DAYS * 86400)]


def build() -> None:
    pairs = pd.read_csv(PAIRS)
    sched = json.loads((OUT / "schedule.json").read_text())
    incomplete = set((OUT / "incomplete.txt").read_text().split()) if (OUT / "incomplete.txt").exists() else set()
    rows, dropped = [], {"no schedule": 0, "polymarket first outcome not Yes": 0, "incomplete trade history": 0}
    for _, r in pairs.iterrows():
        k, p = sched.get(f"k:{r.kalshi_ticker}"), sched.get(f"p:{r.polymarket_condition_id}")
        if not k or not p or not np.isfinite(np.nanmin([k["scheduled"], p["scheduled"]])):
            dropped["no schedule"] += 1
            continue
        if not p.get("first_outcome_is_yes", False):
            dropped["polymarket first outcome not Yes"] += 1
            continue
        if r.polymarket_condition_id in incomplete:
            dropped["incomplete trade history"] += 1
            continue
        anchor = float(np.nanmin([k["scheduled"], p["scheduled"]]))
        s = anchor - HORIZON_H * 3600
        tk = pd.read_csv(OUT / "trades/kalshi" / f"{r.kalshi_ticker}.csv.gz")
        tp = pd.read_csv(OUT / "trades/polymarket" / f"{r.polymarket_condition_id}.csv.gz")
        wk, wp = _window(tk, s), _window(tp, s)
        row = {"pair_id": f"{r.kalshi_ticker}|{r.polymarket_condition_id}", "event_id": r.kalshi_event,
               "cluster": pd.Timestamp(anchor, unit="s", tz="UTC").strftime("%Y-%m-%d"), "s": s,
               "closed_early": bool((np.isfinite(k["stopped"]) and k["stopped"] < s)
                                    or (np.isfinite(p["stopped"]) and p["stopped"] < s))}
        for v, tr, w in (("kalshi", tk, wk), ("polymarket", tp, wp)):
            row[f"price_{v}"] = price_at(tr, s)
            row[f"price_next_{v}"] = price_at(tr, s + NEXT_H * 3600)
            row[f"n_trades_{v}"] = int(len(w))
            usd = w["usd"] if "usd" in w else w["price"] * w["size"]
            row[f"dollar_volume_{v}"] = float(usd.sum()) if len(w) else 0.0
            row[f"hours_stale_{v}"] = float((s - w.ts.max()) / 3600) if len(w) else float("nan")
        rows.append(row)
    df = pd.DataFrame(rows)
    assert "y" not in df.columns
    df.to_parquet(OUT / "pairs_no_outcomes.parquet")
    el = XV.add_disagreement(XV.eligible_pairs(df))
    g = XV.GradeXV1().fit(el["d"].values)
    (ROOT / "models").mkdir(exist_ok=True)
    (ROOT / "models/grade_xv1.json").write_text(json.dumps(g.to_dict(), indent=2))
    el["grade_xv1"] = g.grade(el["d"].values)
    summary = {
        "status": "stage 3: cut-offs frozen, no outcomes joined",
        "pairs_in_table": int(len(pairs)), "pairs_built": int(len(df)), "dropped_before_build": dropped,
        "eligible_pairs": int(len(el)), "eligible_events": int(el.event_id.nunique()),
        "independent_days": int(el.cluster.nunique()),
        "closed_early": int(df.closed_early.sum()),
        "cuts_points": [round(c * 100, 2) for c in g.cuts],
        "letters": {k: int(v) for k, v in el.grade_xv1.value_counts().sort_index().items()},
        "agree_within_fees_share": round(float(el.agree_fees.mean()), 3),
        "disagreement_points": {q: round(float(el.d.quantile(x)) * 100, 2)
                                for q, x in (("median", .5), ("p90", .9), ("max", 1.0))},
        "busiest_day_pairs": int(el.cluster.value_counts().max()) if len(el) else 0,
    }
    (ROOT / "reports/xv_stage3.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    {"download": download, "build": build}[sys.argv[1]]()
