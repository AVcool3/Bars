"""Run the pre-registered Phase 0 backtest on the downloaded data.

    python scripts/run_phase0.py              # build dataset (cached) + evaluate
    python scripts/run_phase0.py --rebuild    # recompute features from raw trades

Writes reports/phase0_results.json, reports/PHASE0.md, models/grade_v0.json,
and copies the results JSON to frontend/public/data/ for the Evidence page.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars import phase0   # noqa: E402

CACHE = Path("data/phase0_dataset.parquet")


def md_report(r: dict) -> str:
    """Plain-English report from the results JSON."""
    n = r["n_markets"]
    lines = [
        "# Phase 0 results: does the grade predict how wrong a price turns out to be?",
        "",
        f"Generated {r['generated_at']} by `scripts/run_phase0.py`, following "
        "[docs/PREREGISTRATION.md](../docs/PREREGISTRATION.md) (deviations D1–D6 listed there).",
        "",
        f"**Sample:** {n['eligible']} eligible resolved markets ({n['train']} train / {n['test']} test). "
        f"Decisions use the **{n['focus_test']} politics + macro test markets** "
        f"({n['focus_test_events']} independent days; {n.get('focus_test_market_events')} events). "
        f"Test markets by venue: {n['by_venue']}.",
        "",
        "## Hypotheses",
        "",
        "| | Test | Estimate | 95% interval | Smallest detectable | Result |",
        "|---|---|---|---|---|---|",
    ]
    for h in r["hypotheses"]:
        ci = h["ci"]
        mde = f"{h['mde']:.4f}" if h.get("mde") is not None else "–"
        lines.append(f"| {h['id']} | {h['title']} | {h['estimate']:+.4f} | {ci[0]:+.4f} to {ci[1]:+.4f} | "
                     f"{mde} | {'**PASS**' if h['passed'] else 'fail'} |")
    lines += ["", "In plain English:", ""] + [f"- **{h['id']}:** {h['plain']}" for h in r["hypotheses"]]
    lines += ["", "## By grade (politics + macro test markets, grade v0)", "",
              "| Grade | Markets | Days | Mean excess Brier | 95% CI | Brier | Calibration slope | Median $ volume (7 d) |",
              "|---|---|---|---|---|---|---|---|"]
    for g in r["by_grade"]["grade_v0"]:
        if "mean_excess_brier" not in g:
            lines.append(f"| {g['grade']} | {g['n']} | | | | | | |")
            continue
        sl = f"{g['calibration_slope']:.2f}" if g.get("calibration_slope") is not None else "–"
        lines.append(f"| {g['grade']} | {g['n']} | {g['events']} | {g['mean_excess_brier']:+.4f} | "
                     f"{g['ci'][0]:+.4f} to {g['ci'][1]:+.4f} | {g['brier']:.4f} | {sl} | "
                     f"${g['median_dollar_volume']:,.0f} |")
    for name in ("volume_only", "grade_v1"):
        lines += ["", f"### {name}", "", "| Grade | Markets | Mean excess Brier | 95% CI |", "|---|---|---|---|"]
        for g in r["by_grade"][name]:
            if "mean_excess_brier" in g:
                lines.append(f"| {g['grade']} | {g['n']} | {g['mean_excess_brier']:+.4f} | "
                             f"{g['ci'][0]:+.4f} to {g['ci'][1]:+.4f} |")
    lines += ["", "## By category (all test markets)", "",
              "| Category | Markets | D − A excess Brier | 95% CI | Price-matched gap | 95% CI |", "|---|---|---|---|---|---|"]
    for c in r["by_category"]:
        if "gap_D_minus_A" in c:
            lines.append(f"| {c['category']} | {c['n']} | {c['gap_D_minus_A']:+.4f} | {c['ci'][0]:+.4f} to "
                         f"{c['ci'][1]:+.4f} | {c['matched_gap']:+.4f} | {c['matched_ci'][0]:+.4f} to "
                         f"{c['matched_ci'][1]:+.4f} |")
        else:
            lines.append(f"| {c['category']} | {c['n']} | too few | | | |")
    lines += ["", "## By venue (politics + macro test markets)", "",
              "| Venue | Markets | D − A excess Brier | 95% CI | Price-matched gap | 95% CI |", "|---|---|---|---|---|---|"]
    for c in r["by_venue"]:
        if "gap_D_minus_A" in c:
            lines.append(f"| {c['venue']} | {c['n']} | {c['gap_D_minus_A']:+.4f} | {c['ci'][0]:+.4f} to "
                         f"{c['ci'][1]:+.4f} | {c['matched_gap']:+.4f} | {c['matched_ci'][0]:+.4f} to "
                         f"{c['matched_ci'][1]:+.4f} |")
        else:
            lines.append(f"| {c['venue']} | {c['n']} | too few | | | |")
    lines += ["", "## Error bars (H4): 90% interval for the price 24 h later", "",
              "| Grade | Test markets | Coverage | 95% CI of coverage | Half-width |", "|---|---|---|---|---|"]
    for c in r["coverage"]:
        ci = c.get("coverage_ci") or [float("nan")] * 2
        lines.append(f"| {c['grade']} | {c['n']} | {c['coverage']:.1%} | {ci[0]:.1%} to {ci[1]:.1%} | "
                     f"±{c['half_width']:.3f} |")
    lines += ["", "With ~100 markets per grade, coverage moves ±3 points by chance, so the registered "
              "87–93% band can fail even for valid intervals; read the CIs."]
    if r.get("robustness"):
        lines += ["", "## Robustness", ""]
        for k, v in r["robustness"].items():
            extra = (f"; price-matched {v['matched_gap']:+.4f} ({v['matched_ci'][0]:+.4f} to "
                     f"{v['matched_ci'][1]:+.4f})") if "matched_gap" in v else ""
            lines.append(f"- **{k}** (n={v['n']}): D − A = {v['gap_D_minus_A']:+.4f} "
                         f"(95% CI {v['ci'][0]:+.4f} to {v['ci'][1]:+.4f}){extra}")
    lines += ["", "## Which inputs track error (Spearman ρ with excess Brier, focus test set)", "",
              "| Input | ρ | n |", "|---|---|---|"]
    for f, v in sorted(r["feature_correlations"].items(), key=lambda kv: -abs(kv[1]["spearman_with_excess_brier"])):
        lines.append(f"| {f} | {v['spearman_with_excess_brier']:+.3f} | {v['n']} |")
    fl = (r.get("exploratory") or {}).get("flags")
    if fl:
        lines += ["", "## Exploratory (not pre-registered): manipulation flags", "",
                  f"{fl['n_flagged']} of {fl['n']} focus test markets tripped at least one flag "
                  "(final-hour volume, last trade vs 24 h average, fresh wallets; thresholds = training 95th pct).",
                  (f"Price-matched Brier gap, flagged − clean: **{fl['matched_gap_flagged_minus_clean']:+.4f}** "
                   f"(95% CI {fl['ci'][0]:+.4f} to {fl['ci'][1]:+.4f}). " if "ci" in fl else "") + f"{fl['note']}."]
    lines += ["", "## Notes", ""] + [f"- {x}" for x in r["notes"]]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--n-boot", type=int, default=5000)
    a = ap.parse_args()
    if CACHE.exists() and not a.rebuild:
        df = pd.read_parquet(CACHE)
    else:
        df = phase0.build_dataset()
        df.to_parquet(CACHE)
    print(f"dataset: {len(df)} markets")
    res, models = phase0.evaluate(df, n_boot=a.n_boot)
    phase0.write(res, models)
    Path("reports/PHASE0.md").write_text(md_report(res))
    pub = Path("frontend/public/data")
    if pub.exists():
        shutil.copy("reports/phase0_results.json", pub / "phase0_results.json")
    for h in res["hypotheses"]:
        print(f"{h['id']:4s} {'PASS' if h['passed'] else 'fail':4s} {h['estimate']:+.4f} {h['ci']}")


if __name__ == "__main__":
    main()
