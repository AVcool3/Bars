"""History extension (pre-registered deviation D7): the FROZEN grade on 2025 data.

The plan, written before any 2025 data was downloaded (docs/PREREGISTRATION.md, D7):

* Take markets that closed 2025-01-01 -> 2026-04-01 (politics + macro only).
* Grade them with the saved models/grade_v0.json. Nothing is refit: the grade's
  z-score statistics and quartile cut-offs all come from the Apr-Aug 2026
  training period.
* PRIMARY test: H1 (grade-D minus grade-A excess Brier) on the POOLED
  out-of-sample set = these 2025 markets + the original Phase 0 focus test set.
  Pooling is the point: the original test failed for lack of independent days,
  and the extension adds many more days.
* Secondary: H1b, H1c, H2 on the pooled set; everything on the extension alone;
  per venue; smallest detectable effect for each.

Everything here works on the tables built by ``bars.phase0.build_dataset`` and
reuses the Phase 0 statistics functions, so the numbers are computed exactly
the same way as the original test.

Main entry point: ``run(ext_raw, original_raw, models)``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import phase0
from .grade import GRADES, GradeV0, VolumeOnly
from .metrics.calibration import brier, cluster_bootstrap, excess_brier
from .metrics.conformal import MondrianConformal


# ---------------------------------------------------------------------------
# 1. Grade a table with the frozen models (no fitting anywhere)
# ---------------------------------------------------------------------------

def apply_frozen(df: pd.DataFrame, models: dict) -> pd.DataFrame:
    """Add eb, brier, grade_v0 and volume_only columns using the saved models.

    ``df`` must already be eligible (see ``phase0.eligible``). Grades use only
    the snapshot features, never the outcome, so this cannot leak.
    """
    df = df.reset_index(drop=True).copy()
    df["eb"] = excess_brier(df.price, df.y)
    df["brier"] = brier(df.price, df.y)
    df["grade_v0"] = GradeV0.from_dict(models["grade_v0"]).grade(df)
    vol = VolumeOnly()
    vol.cuts = models["volume_only_cuts"]          # the saved baseline cut-offs
    df["volume_only"] = vol.grade(df)
    return df


def original_focus_test(original_raw: pd.DataFrame, models: dict) -> pd.DataFrame:
    """Rebuild the exact Phase 0 focus test set and grade it with the frozen models.

    Same steps as ``phase0.evaluate``: eligible -> time split -> test half ->
    politics + macro. The frozen grade IS the grade fitted in that run, so the
    original H1 estimate is reproduced (checked in ``run`` and in the tests).
    """
    _, test = phase0.split(phase0.eligible(original_raw))
    focus = test[test.category.isin(phase0.FOCUS)]
    return apply_frozen(focus, models)


def extension_focus(ext_raw: pd.DataFrame, original_raw: pd.DataFrame, models: dict) -> tuple[pd.DataFrame, int]:
    """Eligible politics + macro extension markets, minus any market that is
    also in the original Phase 0 data (the two windows touch at 2026-04-01).

    Returns (graded table, number of overlapping markets dropped).
    """
    ext = phase0.eligible(ext_raw)
    ext = ext[ext.category.isin(phase0.FOCUS)]
    seen = set(zip(original_raw.venue, original_raw.ticker.astype(str)))
    overlap = np.array([(v, str(t)) in seen for v, t in zip(ext.venue, ext.ticker)], dtype=bool)
    return apply_frozen(ext[~overlap], models), int(overlap.sum())


# ---------------------------------------------------------------------------
# 2. The tests, on any graded table
# ---------------------------------------------------------------------------

def evaluate_set(df: pd.DataFrame, models: dict, n_boot: int = 5000, seed: int = 0,
                 with_coverage: bool = True) -> dict:
    """H1, H1b, H1c and H2 on one graded table, the Phase 0 way.

    * Venue weights W = each venue's share of THIS table (fixed before resampling).
    * Cluster bootstrap over days (column ``cluster``).
    * Each hypothesis carries its smallest detectable effect (``mde``).
    """
    W = df["venue"].value_counts(normalize=True).to_dict()
    boot = dict(n_boot=n_boot, seed=seed)
    h1 = cluster_bootstrap(df, "cluster", lambda d: phase0.gap(d, weights=W), **boot)
    h1b = cluster_bootstrap(df, "cluster", lambda d: phase0.matched_gap(d, "grade_v0", W), **boot)
    # The slope fit is slower, so fewer draws (same as Phase 0).
    h1c = cluster_bootstrap(df, "cluster", lambda d: phase0.slope_gap(d, weights=W),
                            n_boot=min(n_boot, 1000), seed=seed)
    # H2: does the grade beat plain volume? Same resamples for both gaps.
    h2 = cluster_bootstrap(df, "cluster",
                           lambda d: phase0.gap(d, weights=W) - phase0.gap(d, "volume_only", weights=W), **boot)
    hyps = [
        phase0._hyp("H1", "Grade-D markets end up further from the truth than grade-A (excess Brier, D − A)",
                    h1, "", h1["ci"][0] > 0),
        phase0._hyp("H1b", "Same check at the same displayed price (price-matched Brier gap, D − A)",
                    h1b, "", h1b["ci"][0] > 0),
        phase0._hyp("H1c", "Grade-D prices are noisier (calibration slope A − D)",
                    h1c, "", bool(np.isfinite(h1c["ci"][0]) and h1c["ci"][0] > 0)),
        phase0._hyp("H2", "The grade beats a volume-only check", h2, "", h2["ci"][0] > 0),
    ]
    out = {
        "n": int(len(df)),
        "days": int(df.cluster.nunique()),
        "venue_weights": {k: float(v) for k, v in W.items()},
        "grade_counts": {g: int((df.grade_v0 == g).sum()) for g in GRADES},
        "by_venue_n": {v: int((df.venue == v).sum()) for v in sorted(df.venue.unique())},
        "close_range": [str(pd.to_datetime(df.close.min(), unit="s").date()),
                        str(pd.to_datetime(df.close.max(), unit="s").date())] if len(df) else None,
        "hypotheses": hyps,
        "by_grade": phase0.by_grade(df, "grade_v0", n_boot=min(n_boot, 1000)),
        "by_venue": [],
    }
    # Per venue: the plain D - A gap inside each venue (no weights needed).
    for v in sorted(df.venue.unique()):
        s = df[df.venue == v]
        if s.grade_v0.isin(["A"]).any() and s.grade_v0.isin(["D"]).any():
            bs = cluster_bootstrap(s, "cluster", lambda d: phase0.gap(d), n_boot=min(n_boot, 2000), seed=seed)
            out["by_venue"].append({"venue": v, "n": int(len(s)), "days": int(s.cluster.nunique()),
                                    "estimate": bs["estimate"], "ci": bs["ci"]})
    if with_coverage:
        # H4: do the frozen 90% move intervals still cover ~90%?
        conf = MondrianConformal.from_dict(models["conformal"])
        cov, s_all = [], df.dropna(subset=["price_next"])
        for g in GRADES:
            s = s_all[s_all.grade_v0 == g]
            if len(s):
                q = conf.q.get(g, np.inf)
                cov.append({"grade": g, "coverage": float(((s.price_next - s.price).abs() <= q).mean()),
                            "half_width": q, "n": int(len(s))})
        out["coverage"] = cov
    return out


# ---------------------------------------------------------------------------
# 3. Everything D7 asks for
# ---------------------------------------------------------------------------

def run(ext_raw: pd.DataFrame, original_raw: pd.DataFrame, models: dict,
        n_boot: int = 5000, seed: int = 0) -> dict:
    """Extension alone, original test set (sanity check), and the pooled set.

    The pre-registered decision is ``primary_passed`` = pooled H1 CI above 0.
    """
    ext, n_overlap = extension_focus(ext_raw, original_raw, models)
    orig = original_focus_test(original_raw, models)
    pooled = pd.concat([ext.assign(source="2025 extension"), orig.assign(source="Phase 0 test")],
                       ignore_index=True)
    res = {
        "plan": "docs/PREREGISTRATION.md, deviation D7",
        "frozen_model": "models/grade_v0.json (unchanged; sha256 in reports/grade_v0.sha256)",
        "overlap_dropped": n_overlap,
        "extension": evaluate_set(ext, models, n_boot, seed) if len(ext) else None,
        "original_test": evaluate_set(orig, models, n_boot, seed, with_coverage=False),
        "pooled": evaluate_set(pooled, models, n_boot, seed, with_coverage=False),
    }
    p_h1 = res["pooled"]["hypotheses"][0]
    res["primary"] = {"test": "Pooled H1 (D − A excess Brier)", "estimate": p_h1["estimate"],
                      "ci": p_h1["ci"], "mde": p_h1["mde"], "passed": p_h1["passed"]}
    res["primary_passed"] = bool(p_h1["passed"])
    return res
