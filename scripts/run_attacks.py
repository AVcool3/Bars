"""Run every scripted attack over a grid of depths x budgets x seeds, train a
small learning attacker, and write ``reports/attacks.json`` for the frontend.

SIMULATION ONLY. Nothing here touches a real market; the strategies must
never be used on one (that would be illegal market manipulation).

Usage:
    python scripts/run_attacks.py                     # full run (~5-10 min on 4 CPUs)
    python scripts/run_attacks.py --seeds 2 --no-learn --out /tmp/a.json   # quick look

Also prints markdown tables (per-attack detail) to stdout; those numbers are
what reports/ATTACKS.md is written from.

JSON shape (read by the frontend; keep it stable):
    {"status": "final", "generated_at": ISO time,
     "attacks": [{"attack", "depth_usd", "budget_usd", "price_move", "cost_usd",
                  "grade_before", "grade_after", "detected"}, ...],   # mean over seeds
     "learned": {"method", "summary"},
     "notes": [str, ...]}
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))   # so `python scripts/run_attacks.py` finds the bars package

from bars import jsonsafe   # noqa: E402
from bars.grade import GRADES  # noqa: E402
from bars.sim.attacks import ATTACKS, evaluate, fit_grade, training_table  # noqa: E402

SAFETY = "Simulation only; never run against live markets (it would be illegal market manipulation)."


def run_grid(depths, budgets, seeds, grade, attacks=ATTACKS) -> pd.DataFrame:
    """One row per (attack, depth, budget, seed). stale_print uses its own
    fixed small trade, so it is run once per depth, not once per budget."""
    rows, cache = [], {}
    for depth in depths:
        for attack in attacks:
            for budget in (budgets[:1] if attack == "stale_print" else budgets):
                for seed in range(seeds):
                    rows.append(evaluate(attack, depth, budget, seed, grade, _base_cache=cache))
    return pd.DataFrame(rows)


def mean_grade(letters: pd.Series) -> str:
    """Average of letter grades (A=0 ... D=3), rounded back to a letter."""
    idx = letters.map(GRADES.index).mean()
    return GRADES[int(round(idx))]


def aggregate(raw: pd.DataFrame) -> list[dict]:
    """Mean over seeds -> the rows the frontend shows (exact keys required)."""
    out = []
    for (attack, depth, budget), g in raw.groupby(["attack", "depth", "budget_usd"], sort=False):
        out.append({
            "attack": attack,
            "depth_usd": round(float(g["depth_usd"].mean()), 0),
            "budget_usd": round(float(budget), 0),
            "price_move": round(float(g["price_move"].mean()), 4),
            "cost_usd": round(float(g["cost_usd"].mean()), 1),
            "grade_before": mean_grade(g["grade_before"]),
            "grade_after": mean_grade(g["grade_after"]),
            "detected": bool(g["detected"].mean() >= 0.5),   # majority of seeds
        })
    return out


def learned_section(grade, depths, budget, iters, workers, kinds=("table", "linear"), pop=32, n_eps=6,
                    n_eval=48) -> tuple[dict, list[dict]]:
    """Train the CEM attacker(s) and compare with hand-written macros in the same env."""
    from bars.sim.learn import cem
    results = []
    for depth in depths:
        for kind in (kinds if depth == depths[len(depths) // 2] else kinds[:1]):
            t = time.time()
            r = cem(dict(depth=depth, budget=budget, grade=grade), kind=kind, iters=iters, pop=pop,
                    n_eps=n_eps, n_eval=n_eval, workers=workers)
            ev = r["eval"]
            best_macro = max((k for k in ev if k != "learned"), key=lambda k: ev[k]["reward"])
            results.append({"depth": depth, "kind": kind, "budget": budget, "eval": ev,
                            "best_macro": best_macro, "trace": r["trace"], "secs": time.time() - t})
            print(f"[learn] depth {depth} {kind}: learned {ev['learned']['reward']:.2f} vs "
                  f"{best_macro} {ev[best_macro]['reward']:.2f} ({time.time() - t:.0f}s)", flush=True)
    parts = []
    for r in results:
        L, M = r["eval"]["learned"], r["eval"][r["best_macro"]]
        verdict = "beat" if L["reward"] > M["reward"] + 0.25 else ("matched" if L["reward"] > M["reward"] - 0.25
                                                                   else "did worse than")
        parts.append(f"depth {r['depth']} ({r['kind']} policy): learned reward {L['reward']:.2f} "
                     f"(move {100 * L['price_move']:.1f}c, net cost ${L['cost_usd']:.0f}, grade drop "
                     f"{L['grade_drop']:.2f}) {verdict} the best scripted macro '{r['best_macro']}' "
                     f"{M['reward']:.2f} (move {100 * M['price_move']:.1f}c, cost ${M['cost_usd']:.0f})"
                     + (f"; plan: {' > '.join(r['trace'])}" if r["kind"] == "table" else ""))
    summary = (f"Cross-entropy-method policy search in a 12-step (2 h) gymnasium env, budget ${budget:,.0f}, "
               f"reward = cents moved - $100 net cost per cent - 5 per letter of grade drop, "
               f"evaluated on 48 held-out markets. " + " | ".join(parts))
    method = ("Cross-entropy method (CEM) over (a) an open-loop per-step action table and (b) a linear "
              "policy on market features; no deep RL")
    return {"method": method, "summary": summary}, results


def build_notes(raw: pd.DataFrame, n_train: int, seeds: int) -> list[str]:
    """Plain-language notes computed from the run (shown under the table)."""
    g = raw.groupby("attack")
    worse = (raw["grade_after"].map(GRADES.index) > raw["grade_before"].map(GRADES.index))
    better = (raw["grade_after"].map(GRADES.index) < raw["grade_before"].map(GRADES.index))
    raw = raw.assign(worse=worse, better=better)
    by = raw.groupby("attack")[["worse", "better", "rings_flag"]].mean()
    lines = [
        SAFETY,
        f"Toy limit-order-book simulator with a known true probability; grade = GradeV0 fit on {n_train} "
        f"un-attacked simulated markets; each row is the mean of {seeds} seeds.",
        "price_move = last trade before the snapshot with the attack minus without it (same market, same "
        "background traders), in probability units; positive = toward the attacker's target.",
        "cost_usd = attacker's net loss after marking the leftover position at the TRUE probability "
        "(no trading fees in the sim, so wash trades between own wallets are free).",
        "detected = letter grade got worse OR wash_rings (needs maker+taker wallets, which public "
        "Polymarket trade data does not include) flagged a ring containing an attacker wallet; "
        "majority over seeds.",
        f"wash_rings false-positive rate on the un-attacked twins: "
        f"{raw.drop_duplicates(['depth', 'seed', 'snapshot_hour'])['rings_flag_baseline'].mean():.0%}.",
    ]
    for a in by.index:
        lines.append(f"{a}: grade worse in {by.loc[a, 'worse']:.0%} of runs, better in {by.loc[a, 'better']:.0%}, "
                     f"wash_rings flag in {by.loc[a, 'rings_flag']:.0%}.")
    return lines


def tables(raw: pd.DataFrame) -> str:
    """Markdown detail tables for the write-up (printed, not saved)."""
    pd.set_option("display.width", 250)
    raw = raw.assign(gi_b=raw.grade_before.map(GRADES.index), gi_a=raw.grade_after.map(GRADES.index))
    raw = raw.assign(worse=raw.gi_a > raw.gi_b, better=raw.gi_a < raw.gi_b,
                     move_c=100 * raw.price_move, d_score=raw.score_after - raw.score_before,
                     d_conc=raw.concentration_after - raw.concentration_before)
    cols = ["depth_usd", "move_c", "spent_usd", "cost_usd", "d_score", "worse", "better", "rings_flag",
            "detected", "d_log_trades", "d_log_dollar_volume", "d_conc", "washlike_after", "thin_hours_after"]
    t = raw.groupby(["attack", "depth", "budget_usd"], sort=False)[cols].mean().round(3)
    # Cents of displayed move per $100 actually paid to others (blank when nothing was paid).
    t["cents_per_$100"] = (t["move_c"] / (t["spent_usd"] / 100)).where(t["spent_usd"] > 1).round(2)
    return _markdown(t.reset_index())


def candidate_auc(raw: pd.DataFrame) -> str:
    """How well would each candidate feature separate attacked from clean markets?

    Clean = the un-attacked twins (one per depth x seed x snapshot hour);
    attacked = all runs of one attack. Both sets cover the same depths.
    Reported per feature as "AUC / hit rate": AUC = chance a random attacked
    market scores higher than a random clean one (0.5 = useless, 1 = perfect);
    hit rate = share of attacked markets above the clean markets' 95th
    percentile (i.e. flagged at a 5% false-alarm rate).
    """
    feats = [c[3:] for c in raw.columns if c.startswith("ca_")]
    clean = raw.drop_duplicates(["depth", "seed", "snapshot_hour"])   # one row per clean twin
    rows = []
    for attack, g in raw.groupby("attack", sort=False):
        row = {"attack": attack}
        for f in feats:
            c = clean[f"cb_{f}"].fillna(0).values
            a = g[f"ca_{f}"].fillna(0).values
            auc = np.mean((a[:, None] > c[None, :]) + 0.5 * (a[:, None] == c[None, :]))
            hit = np.mean(a > np.quantile(c, 0.95))
            row[f] = f"{auc:.2f} / {hit:.0%}"
        rows.append(row)
    return _markdown(pd.DataFrame(rows))


def _markdown(df: pd.DataFrame) -> str:
    """Tiny DataFrame -> markdown table (avoids needing the `tabulate` package)."""
    def fmt(v):
        if isinstance(v, (bool, np.bool_)):
            return "yes" if v else "no"
        if isinstance(v, float):
            return "" if not np.isfinite(v) else f"{v:g}"
        return str(v)
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--depths", type=float, nargs="+", default=[1, 3, 10, 30, 100])
    ap.add_argument("--budgets", type=float, nargs="+", default=[250, 2500])
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--n-train", type=int, default=300)
    ap.add_argument("--out", default=str(ROOT / "reports" / "attacks.json"))
    ap.add_argument("--no-learn", action="store_true")
    ap.add_argument("--learn-depths", type=float, nargs="+", default=[3, 10, 30])
    ap.add_argument("--learn-budget", type=float, default=2500)
    ap.add_argument("--learn-iters", type=int, default=12)
    ap.add_argument("--learn-pop", type=int, default=32)
    ap.add_argument("--learn-eps", type=int, default=6)
    ap.add_argument("--learn-eval", type=int, default=48)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    grade = fit_grade(args.n_train)
    raw = run_grid(args.depths, args.budgets, args.seeds, grade)
    if not args.quiet:
        print(f"[grid] {len(raw)} attacked markets in {time.time() - t0:.0f}s")
        print(tables(raw))
        print("\nCandidate features: AUC / hit rate at 5% false alarms (attacked vs clean)\n" + candidate_auc(raw))
        tr = training_table(args.n_train)
        tr = tr.assign(grade=grade.grade(tr))
        print("\nTraining panel: median depth by grade\n", tr.groupby("grade").depth.median().round(1).to_string())

    if args.no_learn:
        learned = {"method": "skipped", "summary": "Learning attacker not run (--no-learn)."}
    else:
        learned, _ = learned_section(grade, args.learn_depths, args.learn_budget, args.learn_iters,
                                     args.workers, pop=args.learn_pop, n_eps=args.learn_eps,
                                     n_eval=args.learn_eval)
    report = {
        "status": "final",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "attacks": aggregate(raw),
        "learned": learned,
        "notes": build_notes(raw, args.n_train, args.seeds),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(jsonsafe.dumps(report, indent=2))
    if not args.quiet:
        print(f"\nwrote {out} ({len(report['attacks'])} rows) in {time.time() - t0:.0f}s")
    return report


if __name__ == "__main__":
    main()
