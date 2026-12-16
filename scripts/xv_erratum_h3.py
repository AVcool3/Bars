"""Study 2 erratum: H3 bootstrap with duplicate days (post-hoc, labelled as such).

Problem (found by an outside review after the run): ``more_liquid_gap`` groups
rows by ``pair_id`` and skips any group that doesn't have exactly 2 rows. In a
day-clustered bootstrap, a day drawn twice puts each of its pairs in 4 rows,
so those pairs were silently DROPPED from that draw instead of counted twice.
The point estimate is unaffected (no resampling); the CI is biased.

Fix here: before computing the statistic on a resample, give every drawn copy
of a day its own pair ids (pair_id + "#copy"). Same frozen statistic, same
5,000 draws, same seed. bars/grade_xv.py is NOT edited (it is fingerprinted).
Also re-runs H1v_minus_floor, whose ``mechanical_floor`` de-duplicates by
pair_id and has the same issue.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bars import grade_xv as XV  # noqa: E402
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("s4", ROOT / "scripts/xv_stage4.py")
s4 = importlib.util.module_from_spec(spec); spec.loader.exec_module(s4)


def boot_unique(df, stat, n_boot=5000, seed=0):
    """Day-clustered bootstrap where each drawn copy of a day gets fresh pair ids."""
    rng = np.random.default_rng(seed)
    df = df.reset_index(drop=True)
    pos = [np.asarray(ix) for ix in df.groupby("cluster", sort=False).indices.values()]
    k, draws = len(pos), []
    for _ in range(n_boot):
        pick = rng.integers(0, k, k)
        parts = []
        for j, i in enumerate(pick):
            part = df.take(pos[i]).copy()
            part["pair_id"] = part["pair_id"] + f"#{j}"
            parts.append(part)
        v = stat(pd.concat(parts, ignore_index=True))
        if np.isfinite(v):
            draws.append(v)
    d = np.array(draws)
    return {"estimate": round(float(stat(df)), 5), "ci": [round(float(np.quantile(d, .025)), 5),
            round(float(np.quantile(d, .975)), 5)], "mde": round(float(2.8 * d.std(ddof=1)), 5),
            "pass": bool(np.quantile(d, .025) > 0), "n_boot": int(len(d))}


def main():
    grade = XV.GradeXV1.from_dict(json.loads((ROOT / "models/grade_xv1.json").read_text()))
    pairs = XV.add_disagreement(XV.eligible_pairs(pd.read_parquet(ROOT / "data/xv/stage3/pairs_no_outcomes.parquet")))
    oc = json.loads((ROOT / "data/xv/stage4/outcomes.json").read_text())
    yk = pairs.pair_id.str.split("|").str[0].map(oc["kalshi"])
    yp = pairs.pair_id.str.split("|").str[1].map(oc["polymarket"])
    ok = yk.notna() & yp.notna() & (yk == yp)
    pairs = pairs[ok].copy(); pairs["y"] = yk[ok].astype(int).values
    rows = XV.to_rows(pairs, grade)
    med = pairs["d"].median()
    out = {"note": "Post-hoc erratum: bootstrap with unique pair ids per drawn day. Not pre-registered.",
           "H3": boot_unique(rows[rows.d > med], XV.more_liquid_gap),
           "H1v_minus_floor": boot_unique(rows, lambda d: s4.per_venue_gap(d) - XV.mechanical_floor(d))}
    (ROOT / "reports/xv_study2_erratum.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
