"""Apply the frozen Phase 0 grade to the 2024 US election (deviation D1).

Needs: models/grade_v0.json (from scripts/run_phase0.py) and the data from
scripts/download_election2024.py. Writes aggregate results only:
reports/election2024.json and a section appended to reports/PHASE0.md.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars import jsonsafe, phase0   # noqa: E402


def main():
    models = json.loads(Path("models/grade_v0.json").read_text())
    df = phase0.build_dataset(Path("data/election2024"))
    out = phase0.evaluate_frozen(df, models)
    Path("reports").mkdir(exist_ok=True)
    Path("reports/election2024.json").write_text(jsonsafe.dumps(out, indent=2))
    pub = Path("frontend/public/data")          # the Evidence page reads this copy
    if pub.exists():
        (pub / "election2024.json").write_text(Path("reports/election2024.json").read_text())
    lines = ["", "## Second out-of-sample check: 2024 US election (Polymarket politics, frozen grade)", "",
             f"{out['n']} eligible markets from {out['events']} independent days (clusters). Grade counts: "
             + ", ".join(f"{g} {n}" for g, n in out["grade_counts"].items()) + ".", "",
             "| | Test | Estimate | 95% interval | Smallest detectable | Result |", "|---|---|---|---|---|---|"]
    for h in out["hypotheses"]:
        lines.append(f"| {h['id']} | {h['title']} | {h['estimate']:+.4f} | {h['ci'][0]:+.4f} to "
                     f"{h['ci'][1]:+.4f} | {h['mde']:.4f} | {'**PASS**' if h['passed'] else 'fail'} |")
    lines += ["", "| Grade | n | mean excess Brier | 95% CI | calibration slope |", "|---|---|---|---|---|"]
    for g in out["by_grade"]:
        if "mean_excess_brier" in g:
            sl = f"{g['calibration_slope']:.2f}" if g.get("calibration_slope") is not None else "–"
            lines.append(f"| {g['grade']} | {g['n']} | {g['mean_excess_brier']:+.4f} | "
                         f"{g['ci'][0]:+.4f} to {g['ci'][1]:+.4f} | {sl} |")
    with open("reports/PHASE0.md", "a") as fh:
        fh.write("\n".join(lines) + "\n")
    print(json.dumps({h["id"]: [h["estimate"], h["ci"], h["passed"]] for h in out["hypotheses"]}, indent=1))


if __name__ == "__main__":
    main()
