"""Study 2, stage 4: join outcomes and run every pre-registered test ONCE.

Plan: docs/PREREG_CROSSVENUE.md (tests table, decision rules, X5 and X6).

This file was written and pushed in stage 3, BEFORE any outcome of a matched
pair was downloaded, together with the frozen cut-offs (models/grade_xv1.json).

What it does, in order:
  1. Safety checks: refuses to run if the grade code (bars/grade_xv.py) no
     longer matches its fingerprint, or if models/grade_xv1.json differs from
     the copy committed in git. Either would mean the grade changed after
     the plan was frozen.
  2. ``fetch``: downloads each venue's settled result for every pair in the
     stage 3 table, keeping ONLY the Yes/No result (data/xv/stage4/outcomes.json,
     git-ignored like all raw venue data).
  3. ``run``: joins y using rule X5 (both venues clean and agreeing, else the
     pair is left out and counted), then computes H1, H6, H1s, H1e, H2, H1v,
     H3, H5 and the sensitivity checks with the day-clustered bootstrap
     (5,000 draws, seed 0), applies the decision rules, and writes
     reports/XV_STUDY2.md + reports/xv_study2.json (aggregates only).

Usage:
  .venv/bin/python scripts/xv_stage4.py fetch
  .venv/bin/python scripts/xv_stage4.py run

To change a test later, write a NEW pre-registered plan; do not edit this
file after its first run (the report records this file's sha256).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bars import grade_xv as XV  # noqa: E402
from bars.data import polymarket as pm  # noqa: E402
from bars.data.kalshi import RestClient  # noqa: E402
from bars.metrics.calibration import cluster_bootstrap, price_matched_gap  # noqa: E402
from bars.metrics.consensus import logit_pool  # noqa: E402

STAGE3 = ROOT / "data/xv/stage3"
OUT = ROOT / "data/xv/stage4"
PAIRS_CSV = ROOT / "bars/sources/resolved_outcome_pairs.csv"
MODEL = ROOT / "models/grade_xv1.json"
N_BOOT, SEED = 5000, 0
MDE_K = 2.8                 # smallest detectable effect = 2.8 x bootstrap SD (Phase 0 convention)
MDE_DECISION = 0.02         # decision rule threshold for "the test had enough power"
STALE_H = 6                 # staleness sensitivity: both last trades within 6 h of s
MISMATCH_D = 0.20           # X7 sensitivity: drop pairs more than 20 points apart (possible mismatches)


# ---------------------------------------------------------------------------
# 1. Safety checks
# ---------------------------------------------------------------------------
def check_frozen() -> dict:
    """Stop if the grade code or the frozen cut-offs changed since they were pushed."""
    want = (ROOT / "reports/grade_xv1_code.sha256").read_text().split()[0]
    got = hashlib.sha256((ROOT / "bars/grade_xv.py").read_bytes()).hexdigest()
    if got != want:
        sys.exit(f"bars/grade_xv.py changed (sha256 {got[:12]} != {want[:12]}): refusing to run stage 4")
    # `git diff --quiet HEAD -- file` exits 1 if the working copy differs from the commit.
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(MODEL)], cwd=ROOT).returncode != 0:
        sys.exit("models/grade_xv1.json differs from the committed copy: refusing to run stage 4")
    if subprocess.run(["git", "ls-files", "--error-unmatch", str(MODEL)], cwd=ROOT,
                      capture_output=True).returncode != 0:
        sys.exit("models/grade_xv1.json is not committed: freeze the cut-offs first (stage 3)")
    return {"grade_code_sha256": got,
            "model_sha256": hashlib.sha256(MODEL.read_bytes()).hexdigest(),
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


# ---------------------------------------------------------------------------
# 2. Outcomes (Yes/No result only)
# ---------------------------------------------------------------------------
def kalshi_result(c: RestClient, ticker: str) -> int | None:
    """1 = Yes, 0 = No, None = no clean result. Tries live, then historical endpoint."""
    for path in (f"/markets/{ticker}", f"/historical/markets/{ticker}"):
        try:
            d = c.get(path)
        except Exception:            # 404 on the endpoint that doesn't hold it
            d = None
        m = (d or {}).get("market")
        if m:
            return {"yes": 1, "no": 0}.get(m.get("result"))
    return None


def poly_result(cid: str) -> int | None:
    """1 = Yes, 0 = No, None = no clean result (pm.resolved_outcome)."""
    # closed=true is required: without it Gamma returns nothing for settled markets.
    d = pm.get_json(f"{pm.GAMMA}/markets", {"condition_ids": cid, "closed": "true", "limit": 1})
    ms = d if isinstance(d, list) else []
    return pm.resolved_outcome(ms[0]) if ms else None


def fetch() -> None:
    check_frozen()
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(STAGE3 / "pairs_no_outcomes.parquet")
    k_t = sorted({p.split("|")[0] for p in df.pair_id})
    p_c = sorted({p.split("|")[1] for p in df.pair_id})
    c = RestClient()
    with ThreadPoolExecutor(8) as ex:
        kr = dict(zip(k_t, ex.map(lambda t: kalshi_result(c, t), k_t)))
        pr = dict(zip(p_c, ex.map(poly_result, p_c)))
    (OUT / "outcomes.json").write_text(json.dumps({"kalshi": kr, "polymarket": pr}))
    print(f"outcomes: kalshi {sum(v is not None for v in kr.values())}/{len(kr)} clean, "
          f"polymarket {sum(v is not None for v in pr.values())}/{len(pr)} clean")


# ---------------------------------------------------------------------------
# 3. Statistics
# ---------------------------------------------------------------------------
def boot(df: pd.DataFrame, stat) -> dict:
    """Day-clustered bootstrap -> estimate, 95% CI, MDE, pass (CI lower bound > 0)."""
    if len(df) == 0:
        return {"estimate": None, "ci": [None, None], "mde": None, "pass": False, "n": 0, "days": 0}
    r = cluster_bootstrap(df, "cluster", stat, n_boot=N_BOOT, seed=SEED)
    sd = float(np.std(r["draws"], ddof=1)) if len(r["draws"]) > 1 else float("nan")

    def f(x):
        return None if x is None or not np.isfinite(x) else round(float(x), 5)
    return {"estimate": f(r["estimate"]), "ci": [f(r["ci"][0]), f(r["ci"][1])],
            "mde": f(MDE_K * sd), "pass": bool(np.isfinite(r["ci"][0]) and r["ci"][0] > 0),
            "n": int(len(df)), "days": int(df["cluster"].nunique()),
            "n_boot": r["n_boot"], "n_nan": r["n_nan"]}


def per_venue_gap(rows: pd.DataFrame) -> float:
    """H1v: price-matched Brier gap D - A within each venue, averaged 50/50."""
    g = [price_matched_gap(rows[rows.venue == v], "grade_xv1", value_col="brier") for v in XV.VENUES]
    return float(np.mean(g)) if all(np.isfinite(g)) else float("nan")


def plain_gap(df: pd.DataFrame, col: str, value: str) -> float:
    a, z = df.loc[df[col] == "A", value], df.loc[df[col] == "D", value]
    return float(z.mean() - a.mean()) if len(a) and len(z) else float("nan")


def with_mean_price(cons: pd.DataFrame) -> pd.DataFrame:
    """Sensitivity: plain average of the two venues instead of the log-odds pool."""
    c = cons.copy()
    c["price"] = c["price_mean"]
    c["brier"] = (c["price"] - c["y"]) ** 2
    nxt = c[["price_next_kalshi", "price_next_polymarket"]].mean(axis=1)
    c["move2"] = (nxt - c["price"]) ** 2
    return c


def run() -> None:
    frozen = check_frozen()
    grade = XV.GradeXV1.from_dict(json.loads(MODEL.read_text()))
    df = pd.read_parquet(STAGE3 / "pairs_no_outcomes.parquet")
    pairs = XV.add_disagreement(XV.eligible_pairs(df))

    # Topic (X6): macro = matched by Fed code.
    pb = pd.read_csv(PAIRS_CSV)
    pb["pair_id"] = pb.kalshi_ticker + "|" + pb.polymarket_condition_id
    pairs = pairs.merge(pb[["pair_id", "pair_by"]], on="pair_id", how="left")
    pairs["topic"] = np.where(pairs.pair_by == "fed", "macro", "politics")
    # H2's comparison grade uses only volume, computed on all eligible pairs (outcome-blind).
    pairs["grade_vol"] = XV.volume_grade(pairs)

    # Rule X5: join y only where both venues are clean and agree.
    oc = json.loads((OUT / "outcomes.json").read_text())
    yk = pairs.pair_id.str.split("|").str[0].map(oc["kalshi"])
    yp = pairs.pair_id.str.split("|").str[1].map(oc["polymarket"])
    clean = yk.notna() & yp.notna()
    agree = clean & (yk == yp)
    diverged = pairs.loc[clean & (yk != yp), "pair_id"].tolist()
    excluded = {"eligible_pairs": int(len(pairs)),
                "no_clean_result": int((~clean).sum()),
                "settled_differently": int(len(diverged))}
    pairs = pairs[agree].copy()
    pairs["y"] = yk[agree].astype(int).values

    cons = XV.to_consensus_rows(pairs, grade)
    cons["grade_vol"] = pairs["grade_vol"].values
    rows = XV.to_rows(pairs, grade)

    res: dict = {"frozen": frozen, "cuts_points": [round(c * 100, 2) for c in grade.cuts],
                 "exclusions_X5": excluded, "settled_differently": diverged,
                 "letters": cons.grade_xv1.value_counts().sort_index().to_dict(),
                 "n_pairs": int(len(cons)), "independent_days": int(cons.cluster.nunique()),
                 "tests": {}, "sensitivity": {}}
    T = res["tests"]
    T["H1"] = boot(cons, XV.h1_primary)
    T["H6"] = boot(cons.dropna(subset=["move2"]), XV.h6_move)
    T["H1s"] = boot(cons, XV.h1s_spearman)
    T["H1e"] = boot(cons, lambda d: plain_gap(d, "grade_xv1", "eb"))
    T["H2"] = boot(cons, XV.h2_beats_volume)
    floor = XV.mechanical_floor(rows)
    T["H1v"] = boot(rows, per_venue_gap)
    T["H1v"]["mechanical_floor"] = round(floor, 5) if np.isfinite(floor) else None
    T["H1v_minus_floor"] = boot(rows, lambda d: per_venue_gap(d) - XV.mechanical_floor(d))
    med = pairs["d"].median()
    T["H3"] = boot(rows[rows.d > med], XV.more_liquid_gap)
    c5 = cons.copy()
    c5["fee_grp"] = np.where(c5.d > XV.AGREE_WITHIN, "D", "A")
    T["H5"] = boot(c5, lambda d: price_matched_gap(d, "fee_grp", value_col="brier"))

    # Sensitivity checks (reported; cannot rescue a failed H1).
    S = res["sensitivity"]
    cm = with_mean_price(cons)
    fresh = cons[(cons.hours_stale_kalshi <= STALE_H) & (cons.hours_stale_polymarket <= STALE_H)]
    busiest = cons.cluster.value_counts().idxmax() if len(cons) else None
    variants = {"plain_average": cm, f"stale_le_{STALE_H}h": fresh,
                "drop_busiest_day": cons[cons.cluster != busiest],
                "politics": cons[cons.topic == "politics"], "macro": cons[cons.topic == "macro"],
                "drop_d_over_20pts": cons[cons.d <= MISMATCH_D]}
    for name, d in variants.items():
        S[name] = {"H1": boot(d, XV.h1_primary), "H6": boot(d.dropna(subset=["move2"]), XV.h6_move)}
    S["drop_busiest_day"]["day"] = busiest

    # Decision rules (fixed in the plan).
    h1, h6 = T["H1"], T["H6"]
    if h1["pass"]:
        letter = "PASS: XV1 becomes the letter for questions on both venues; v0 letter removed."
    elif h1["mde"] is not None and h1["mde"] <= MDE_DECISION:
        letter = "FAIL with enough power: the letter is dropped; consensus and gap shown as information only."
    else:
        letter = ("INCONCLUSIVE: H1 did not pass and could not detect a 0.02 effect. "
                  "The letter decision passes to the prospective test; the site shows the gap without a letter.")
    width = ("PASS: disagreement is added to the error-bar width." if h6["pass"]
             else "Not passed: bar width is not changed by disagreement.")
    res["decision"] = {"letter": letter, "bar_width": width}
    (ROOT / "reports/xv_study2.json").write_text(json.dumps(res, indent=2, default=str))
    write_md(res)
    print(json.dumps({k: res[k] for k in ("n_pairs", "independent_days", "exclusions_X5", "decision")}, indent=2))
    print(json.dumps({k: (v["estimate"], v["ci"], v["mde"]) for k, v in T.items()}, indent=2))


def write_md(res: dict) -> None:
    """Plain-language report. Numbers are Brier units unless stated."""
    def row(name, r, role):
        ci = r["ci"]
        return (f"| {name} | {role} | {r['estimate']} | [{ci[0]}, {ci[1]}] | {r['mde']} | "
                f"{'yes' if r['pass'] else 'no'} | {r['n']} / {r['days']} |")
    roles = {"H1": "**primary: decides the letter**", "H6": "**decides bar width**",
             "H1s": "rank correlation", "H1e": "excess Brier", "H2": "beats volume grade?",
             "H1v": "per venue", "H1v_minus_floor": "per venue minus arithmetic floor",
             "H3": "busier venue more right?", "H5": "gap > 2 pts (fees)"}
    L = ["# Study 2 (XV1, cross-venue agreement): results", "",
         "Pre-registered in `docs/PREREG_CROSSVENUE.md`. Every test below was run once.",
         "Positive = works in the claimed direction. CI = 95% day-clustered bootstrap.",
         "MDE = smallest effect the test could reliably detect.", "",
         "## Decision", "", f"* **Letter:** {res['decision']['letter']}",
         f"* **Bar width:** {res['decision']['bar_width']}", "",
         f"Pairs scored: **{res['n_pairs']}** over **{res['independent_days']}** independent days. "
         f"Cut-offs (points of disagreement): {res['cuts_points']}. Letters: {res['letters']}.", "",
         f"Left out under rule X5: {res['exclusions_X5']}.", "",
         "## Tests", "", "| Test | Role | Estimate | 95% CI | MDE | Passed | Pairs / days |",
         "|---|---|---|---|---|---|---|"]
    L += [row(k, v, roles.get(k, "")) for k, v in res["tests"].items()]
    L += ["", f"H1v arithmetic floor (built in, not evidence): {res['tests']['H1v'].get('mechanical_floor')}", "",
          "## Sensitivity checks (cannot rescue a failed H1)", "",
          "| Variant | H1 estimate | H1 CI | H6 estimate | H6 CI | Pairs / days |", "|---|---|---|---|---|---|"]
    for k, v in res["sensitivity"].items():
        L.append(f"| {k} | {v['H1']['estimate']} | {v['H1']['ci']} | {v['H6']['estimate']} | "
                 f"{v['H6']['ci']} | {v['H1']['n']} / {v['H1']['days']} |")
    if res["settled_differently"]:
        L += ["", "## Pairs the two venues settled differently", "",
              "Left out of every test (X5); listed because it is evidence about matching difficulty.", ""]
        L += [f"* `{p}`" for p in res["settled_differently"]]
    L += ["", "## Fingerprints", "", "```", json.dumps(res["frozen"], indent=2), "```", ""]
    (ROOT / "reports/XV_STUDY2.md").write_text("\n".join(L))


if __name__ == "__main__":
    {"fetch": fetch, "run": run}[sys.argv[1]]()
