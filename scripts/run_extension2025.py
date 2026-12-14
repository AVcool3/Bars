"""Run the pre-registered 2025 history extension (deviation D7).

    python scripts/run_extension2025.py              # build dataset (cached) + evaluate
    python scripts/run_extension2025.py --rebuild    # recompute features from raw trades

Needs the downloads in data/ext2025/ (see docs/PREREGISTRATION.md, D7, for the
exact commands), the original Phase 0 dataset cache (data/phase0_dataset.parquet)
and the frozen models/grade_v0.json. Nothing is refit.

Writes aggregate results only (raw venue data never leaves data/):
  reports/extension2025.json   - every number
  reports/EXTENSION2025.md     - plain-English report
  reports/PHASE0.md            - a short section pointing to it (replaced on rerun)
  frontend/public/data/extension2025.json - copy for the Evidence page
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars import extension as X        # noqa: E402
from bars import jsonsafe, phase0      # noqa: E402

EXT_DIR = Path("data/ext2025")
CACHE = Path("data/ext2025_dataset.parquet")
ORIGINAL_CACHE = Path("data/phase0_dataset.parquet")
MARK = "<!-- D7 extension section -->"   # lets a rerun replace its own section in PHASE0.md


def fmt(h: dict) -> str:
    """One hypothesis as a markdown table row."""
    lo, hi = h["ci"]
    return (f"| {h['id']} | {h['title']} | {h['estimate']:+.4f} | {lo:+.4f} to {hi:+.4f} "
            f"| {h['mde']:.3f} | {'pass' if h['passed'] else 'fail'} |")


def md_report(r: dict) -> str:
    """Plain-English report from the results JSON."""
    e, o, p, pr = r["extension"], r["original_test"], r["pooled"], r["primary"]
    verdict = ("**PASSED**: grade-D markets ended up measurably further from the truth than grade-A."
               if pr["passed"] else
               "**did not pass**: the interval still includes zero.")
    lines = [
        "# 2025 history extension: the frozen grade on more independent days (D7)",
        "",
        "Plan written and pushed before any 2025 data was downloaded: "
        "`docs/PREREGISTRATION.md`, deviation D7. The grade is the frozen "
        "`models/grade_v0.json`, applied unchanged.",
        "",
        "## Headline",
        "",
        f"The pre-registered test (pooled H1) {verdict}",
        f"Estimate {pr['estimate']:+.4f}, 95% CI {pr['ci'][0]:+.4f} to {pr['ci'][1]:+.4f}, "
        f"smallest detectable effect {pr['mde']:.3f} "
        f"(was {o['hypotheses'][0]['mde']:.3f} on the original test set alone).",
        "",
        "| Set | Markets | Independent days | Closes |",
        "|---|---|---|---|",
        f"| 2025 extension | {e['n']} | {e['days']} | {e['close_range'][0]} → {e['close_range'][1]} |",
        f"| Original Phase 0 test | {o['n']} | {o['days']} | {o['close_range'][0]} → {o['close_range'][1]} |",
        f"| **Pooled** | **{p['n']}** | **{p['days']}** | |",
        "",
        f"Markets dropped because they were also in the original data: {r['overlap_dropped']}.",
        "",
    ]
    for title, s in (("Pooled (the decision)", p), ("2025 extension alone", e),
                     ("Original Phase 0 test (re-computed with the frozen grade)", o)):
        lines += [f"## {title}", "",
                  "| Test | What it checks | Estimate | 95% CI | Smallest detectable | Result |",
                  "|---|---|---|---|---|---|", *[fmt(h) for h in s["hypotheses"]], "",
                  "Grade counts: " + ", ".join(f"{g} {n}" for g, n in s["grade_counts"].items()) + ".",
                  ""]
        if s["by_venue"]:
            lines += ["| Venue | Markets | Days | D − A | 95% CI |", "|---|---|---|---|---|"]
            lines += [f"| {v['venue']} | {v['n']} | {v['days']} | {v['estimate']:+.4f} "
                      f"| {v['ci'][0]:+.4f} to {v['ci'][1]:+.4f} |" for v in s["by_venue"]]
            lines.append("")
    if e.get("coverage"):
        lines += ["## Do the frozen 90% move intervals still cover 90% in 2025?", "",
                  "| Grade | Coverage | Half-width | n |", "|---|---|---|---|"]
        lines += [f"| {c['grade']} | {c['coverage']:.1%} | ±{c['half_width']:.2f} | {c['n']} |"
                  for c in e["coverage"]]
        lines.append("")
    lines += [
        "## How to read this",
        "",
        "* The original Phase 0 result (fail) stays the primary pre-registered result. "
        "This is the third test of the same frozen grade (Phase 0, 2024 election, D7); "
        "all three are reported side by side.",
        "* The grade's cut-offs come from Apr–Aug 2026, so 2025 grade counts need not be 25% each.",
        "* Excess Brier rewards timid prices (deviation D2), so H1b and H1c are reported next to H1.",
        "* Aggregate statistics only; raw venue data stays in data/ (git-ignored).",
        "",
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--n-boot", type=int, default=5000)
    a = ap.parse_args()

    # The frozen model must be the one that was published.
    model_path = Path("models/grade_v0.json")
    want = Path("reports/grade_v0.sha256").read_text().split()[0]
    got = hashlib.sha256(model_path.read_bytes()).hexdigest()
    if got != want:
        sys.exit(f"models/grade_v0.json changed (sha256 {got[:12]}… ≠ {want[:12]}…): refusing to run D7")
    models = json.loads(model_path.read_text())

    if CACHE.exists() and not a.rebuild:
        ext_raw = pd.read_parquet(CACHE)
    else:
        ext_raw = phase0.build_dataset(EXT_DIR)
        ext_raw.to_parquet(CACHE)
    original_raw = pd.read_parquet(ORIGINAL_CACHE)
    print(f"2025 rows: {len(ext_raw)}   original rows: {len(original_raw)}", flush=True)

    res = X.run(ext_raw, original_raw, models, n_boot=a.n_boot)
    res["model_sha256"] = got

    reports = Path("reports")
    (reports / "extension2025.json").write_text(jsonsafe.dumps(res, indent=2))
    (reports / "EXTENSION2025.md").write_text(md_report(res))
    pub = Path("frontend/public/data")
    if pub.exists():
        (pub / "extension2025.json").write_text((reports / "extension2025.json").read_text())

    # A short section in PHASE0.md, replaced (not duplicated) on every rerun.
    pr = res["primary"]
    section = (f"{MARK}\n## Third check: 2025 history extension (D7, frozen grade)\n\n"
               f"Pooled H1 over {res['pooled']['n']} markets on {res['pooled']['days']} independent days: "
               f"{pr['estimate']:+.4f} (95% CI {pr['ci'][0]:+.4f} to {pr['ci'][1]:+.4f}), "
               f"smallest detectable effect {pr['mde']:.3f}: **{'pass' if pr['passed'] else 'fail'}**. "
               f"Full report: `reports/EXTENSION2025.md`.\n{MARK}\n")
    p0 = reports / "PHASE0.md"
    text = p0.read_text()
    if MARK in text:
        head, _, rest = text.partition(MARK)
        _, _, tail = rest.partition(MARK + "\n")
        text = head + section + tail
    else:
        text = text.rstrip("\n") + "\n\n" + section
    p0.write_text(text)
    print(json.dumps(res["primary"], indent=2))


if __name__ == "__main__":
    main()
