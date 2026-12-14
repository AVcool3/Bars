"""Exploratory follow-up to the 2025 extension (D7). NOT pre-registered.

The pre-registered D7 test (scripts/run_extension2025.py) is the decision.
This script only asks "why did it come out that way?" on the same 2025
markets, so its numbers are leads to test later, never results:

  1. Average excess Brier per frozen grade, with day-clustered 95% CIs.
     (Excess Brier = (price - outcome)^2 - price*(1-price); 0 means the price
     was as accurate as it claimed to be. Positive = worse than it claimed.)
  2. Spearman correlation of each trade feature with excess Brier.
     We use excess Brier, not plain Brier, because plain Brier mostly
     tracks how close the price is to 50% (see dist_from_half), which would
     make any feature correlated with price look "predictive".
  3. Excess Brier by quoted-spread quartile, to re-check the earlier
     "spread alone looks promising" lead from Phase 0.

Run after scripts/run_extension2025.py (it reuses its cached dataset):
    .venv/bin/python scripts/explore_extension2025.py
Writes reports/EXTENSION2025_EXPLORATORY.md and .json (aggregates only).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bars import extension as X  # noqa: E402
from bars.phase0 import cluster_bootstrap  # noqa: E402

# Features to check. Change this list to explore others; names are the
# columns of data/ext2025_dataset.parquet.
FEATURES = ["log_dollar_volume", "log_trades", "log_staleness", "log_amihud", "roll_spread",
            "quoted_spread", "concentration", "washlike_share", "thin_hours_share", "volatility",
            "dist_from_half"]
N_BOOT = 2000  # bootstrap draws for each CI; raise for tighter CI estimates
SEED = 0


def mean_eb_ci(df: pd.DataFrame) -> dict:
    """Mean excess Brier with a 95% CI that resamples whole days (D6)."""
    b = cluster_bootstrap(df, "cluster", lambda d: float(d["eb"].mean()), n_boot=N_BOOT, seed=SEED)
    return {"n": int(len(df)), "days": int(df["cluster"].nunique()),
            "mean_excess_brier": b["estimate"], "ci": b["ci"]}


def main() -> None:
    models = json.loads((ROOT / "models/grade_v0.json").read_text())
    ext_path = ROOT / "data/ext2025_dataset.parquet"
    if not ext_path.exists():
        sys.exit("Run scripts/run_extension2025.py first (it builds data/ext2025_dataset.parquet).")
    ext = pd.read_parquet(ext_path)
    orig = pd.read_parquet(ROOT / "data/phase0_dataset.parquet")

    # Same 2025 politics+macro markets as the pre-registered test, frozen grade applied.
    e, _ = X.extension_focus(ext, orig, models)

    # 1. Excess Brier per grade.
    by_grade = {g: mean_eb_ci(e[e.grade_v0 == g]) for g in ["A", "B", "C", "D"]}

    # 2. Which features move with excess Brier?
    corr = {}
    for f in FEATURES:
        s = e[[f, "eb"]].replace([np.inf, -np.inf], np.nan).dropna()
        if len(s) > 50:
            corr[f] = {"spearman_with_excess_brier": float(s[f].corr(s["eb"], method="spearman")),
                       "n": int(len(s))}

    # 3. Quoted-spread quartiles (only markets where a quote was available).
    q = e.dropna(subset=["quoted_spread"]).copy()
    q["quartile"] = pd.qcut(q["quoted_spread"].rank(method="first"), 4, labels=["Q1 tightest", "Q2", "Q3", "Q4 widest"])
    by_spread = {str(k): mean_eb_ci(g) for k, g in q.groupby("quartile", observed=True)}

    out = {"status": "exploratory", "not_preregistered": True, "n": int(len(e)),
           "days": int(e["cluster"].nunique()), "by_grade": by_grade,
           "feature_correlations": corr, "by_quoted_spread_quartile": by_spread}
    (ROOT / "reports/extension2025_exploratory.json").write_text(json.dumps(out, indent=2))

    # Markdown report.
    f3 = lambda x: f"{x:+.4f}"
    lines = ["# 2025 extension: exploratory follow-up (NOT pre-registered)", "",
             "These are leads, not results. The decision is the pre-registered test in "
             "`reports/EXTENSION2025.md`. Same 2025 politics+macro markets "
             f"({out['n']} markets, {out['days']} independent days), frozen grade applied.", "",
             "## Excess Brier by grade (0 = as accurate as the price claimed; higher = worse)", "",
             "| Grade | Markets | Days | Mean excess Brier | 95% CI |", "|---|---|---|---|---|"]
    for g, r in by_grade.items():
        lines.append(f"| {g} | {r['n']} | {r['days']} | {f3(r['mean_excess_brier'])} | "
                     f"{f3(r['ci'][0])} to {f3(r['ci'][1])} |")
    lines += ["", "## Spearman correlation of each feature with excess Brier", "",
              "| Feature | Markets | Correlation |", "|---|---|---|"]
    for f, r in sorted(corr.items(), key=lambda kv: -abs(kv[1]["spearman_with_excess_brier"])):
        lines.append(f"| {f} | {r['n']} | {r['spearman_with_excess_brier']:+.3f} |")
    lines += ["", "## Excess Brier by quoted-spread quartile", "",
              "| Quartile | Markets | Days | Mean excess Brier | 95% CI |", "|---|---|---|---|---|"]
    for k, r in by_spread.items():
        lines.append(f"| {k} | {r['n']} | {r['days']} | {f3(r['mean_excess_brier'])} | "
                     f"{f3(r['ci'][0])} to {f3(r['ci'][1])} |")
    lines += ["", "Aggregate statistics only; raw venue data stays in data/ (git-ignored).", ""]
    (ROOT / "reports/EXTENSION2025_EXPLORATORY.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
