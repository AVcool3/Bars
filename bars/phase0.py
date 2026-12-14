"""Phase 0: does the grade predict how wrong a price turns out to be?

Implements docs/PREREGISTRATION.md step by step:

1. ``build_dataset``: one row per resolved market: price at the snapshot
   (24 h before the *scheduled* close, deviation D6), outcome, every grade
   input (computed only from data before the snapshot), and the price 24 h
   later (for the move interval). Markets that had already stopped trading
   at the snapshot (closed early because the event happened) are dropped.
2. ``split``: per venue, markets whose scheduled close is before the 70%
   time cut-off = train; everything at or after it = test (ties stay together).
3. ``evaluate``: fits grade v0 / volume-only / v1, the conformal intervals and
   calibration bands on train, then computes every hypothesis on the
   politics + macro ("focus") test markets, with cluster-bootstrap CIs that
   resample whole clusters (calendar days of the scheduled close, deviation D6).

Outputs are aggregate statistics only (see docs/DATA_POLICY.md).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import jsonsafe
from .flags import SIGNALS, any_flag, fit_thresholds, flag_features
from .features import price_at, snapshot_features
from .grade import GRADES, GradeV0, GradeV1, VolumeOnly
from .metrics.calibration import (brier, calibration_slope, cluster_bootstrap, excess_brier,
                                  price_matched_gap, reliability_bins, wilson_interval)
from .metrics.conformal import CalibrationBands, MondrianConformal

FOCUS = ("politics", "macro")
HORIZON_H = 24
P_MIN, P_MAX, MIN_TRADES = 0.05, 0.95, 5


# ---------------------------------------------------------------------------
# 1. Dataset
# ---------------------------------------------------------------------------
def _close_ts(v) -> float:
    """Kalshi close times are ISO strings, Polymarket ones unix seconds."""
    if isinstance(v, str):
        return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
    return float(v)


def _load(path: Path) -> pd.DataFrame | None:
    try:
        return pd.read_csv(path)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return None


def _schedule(vd: Path, venue: str) -> dict:
    """{ticker: (scheduled_close, actual_close)} from <venue>/schedule.csv.

    Kalshi: scheduled = expected_expiration_time if the market may close early,
    else close_time (fixed in advance). Polymarket: scheduled = endDate,
    actual = closedTime (when trading stopped). Missing file -> {}.
    """
    sc = _load(vd / "schedule.csv")
    if sc is None:
        return {}
    sc = sc.drop_duplicates("ticker", keep="last")
    out = {}
    for r in sc.to_dict("records"):
        if venue == "kalshi":
            if not r.get("found", True) or not isinstance(r.get("close_time"), str):
                continue
            actual = _close_ts(r["close_time"])
            early = str(r.get("can_close_early")).lower() == "true"
            exp = r.get("expected_expiration_time")
            sched = _close_ts(exp) if (early and isinstance(exp, str)) else actual
            out[r["ticker"]] = (max(sched, actual) if early else sched, actual)
        else:
            if pd.isna(r.get("end_date")):
                continue
            actual = float(r["closed_time"]) if not pd.isna(r.get("closed_time")) else float(r["end_date"])
            out[r["ticker"]] = (float(r["end_date"]), actual)
    return out


def build_dataset(data_dir: Path = Path("data"), horizon_h: float = HORIZON_H, log=print) -> pd.DataFrame:
    """One row per market, all venues. Markets with no data file are skipped.

    Snapshot (deviation D6, after the independent review): ``s`` = scheduled
    close - 24 h, where the scheduled close is fixed when the market is
    created. A market's own close time moves earlier when the event happens
    ("closes early"), so anchoring ``s`` to it would select on the outcome.
    Markets that stopped trading before ``s`` are dropped (their answer was
    already known at the snapshot). If no schedule file exists the old rule
    (actual close) is used and ``schedule_known`` is False.
    """
    rows = []
    for venue in ("kalshi", "polymarket"):
        vd = Path(data_dir) / venue
        frames = [f for f in (_load(vd / "markets.csv"), _load(vd / "markets_extra.csv")) if f is not None]
        if not frames:
            continue
        meta = pd.concat(frames, ignore_index=True).drop_duplicates("ticker")
        incomplete = set((vd / "incomplete.txt").read_text().split()) if (vd / "incomplete.txt").exists() else set()
        sched = _schedule(vd, venue)
        if venue == "kalshi" and sched:
            # Outcome-symmetric events: when every sampled market of an event stopped
            # trading at the same moment (an election is called, a winner is named,
            # a data release lands), the close time does not depend on which market
            # resolves YES, so it is a fair anchor. Kalshi's expected_expiration for
            # these is often weeks later (certification), which would wrongly drop
            # them. Only events whose markets close at different times (the classic
            # "will X happen by T" that ends early only on YES) use the schedule.
            ev_close = {}
            for r in meta.to_dict("records"):
                if r["ticker"] in sched:
                    ev_close.setdefault(r.get("event") or r["ticker"], []).append(sched[r["ticker"]][1])
            symmetric = {e for e, c in ev_close.items() if len(c) >= 2 and max(c) - min(c) <= 300}
            for r in meta.to_dict("records"):
                if r["ticker"] in sched and (r.get("event") or r["ticker"]) in symmetric:
                    actual = sched[r["ticker"]][1]
                    sched[r["ticker"]] = (actual, actual)
        n_missing = n_early = n_nosched = 0
        for r in meta.to_dict("records"):
            trades = _load(vd / "trades" / f"{r['ticker']}.csv.gz")
            if trades is None or r["ticker"] in incomplete:
                n_missing += 1
                continue
            if sched:
                if r["ticker"] not in sched:
                    n_nosched += 1
                    continue
                scheduled, actual = sched[r["ticker"]]
            else:
                scheduled = actual = _close_ts(r["close_time"])
            s = scheduled - horizon_h * 3600
            if actual < s:            # already over at the snapshot: not a forecast
                n_early += 1
                continue
            candles = _load(vd / "candles" / f"{r['ticker']}.csv.gz") if venue == "kalshi" else None
            f = snapshot_features(trades, s, venue, candles)
            f.update(flag_features(trades, s))   # warning signals (not used by GradeV0)
            mid = np.nan
            if candles is not None and len(candles):
                c = candles[candles.ts <= s].dropna(subset=["bid", "ask"])
                if len(c):
                    last = c.sort_values("ts").iloc[-1]
                    if 0 < last.bid <= last.ask < 1:
                        mid = (last.bid + last.ask) / 2
            end = min(actual, scheduled)
            rows.append({
                "venue": venue, "ticker": r["ticker"], "category": r["category"],
                "event": f"{venue}:{r.get('event') or r['ticker']}",
                # Cluster = calendar day of the scheduled close, across venues: markets
                # resolving the same day share shocks (e.g. one national polling miss
                # on election night). Coarser than events, so CIs are wider and honest.
                "cluster": "day:" + datetime.fromtimestamp(scheduled, timezone.utc).strftime("%Y-%m-%d"),
                "close": scheduled, "actual_close": actual, "s": s,
                "closed_early": bool(actual < scheduled - 60), "schedule_known": bool(sched),
                "y": 1 if r["result"] == "yes" else 0, "volume_lifetime": r.get("volume"),
                "price_next": price_at(trades, end),          # last trade before trading stopped (<= s + 24 h)
                "mid": mid, **f,
            })
        log(f"{venue}: {len(meta)} sampled, {n_missing} without usable trade data, "
            f"{n_nosched} without a schedule, {n_early} already over at the snapshot")
    return pd.DataFrame(rows)


def eligible(df: pd.DataFrame) -> pd.DataFrame:
    """Pre-registered filters: undecided at the snapshot and at least 5 recent trades."""
    return df[df.price.between(P_MIN, P_MAX) & (df.n_trades >= MIN_TRADES)].reset_index(drop=True)


def split(df: pd.DataFrame, train_frac: float = 0.7) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per venue: scheduled close before the 70% time cut-off = train, the rest = test.

    Using a cut-off time (not a row count) keeps markets that close at the same
    moment, e.g. 221 markets on election night, on the same side (review finding 9).
    """
    tr, te = [], []
    for _, g in df.groupby("venue"):
        cut = np.sort(g["close"].values)[int(round(train_frac * (len(g) - 1)))]
        tr.append(g[g["close"] < cut])
        te.append(g[g["close"] >= cut])
    return pd.concat(tr, ignore_index=True), pd.concat(te, ignore_index=True)


# ---------------------------------------------------------------------------
# 2. Statistics used by the hypotheses
# ---------------------------------------------------------------------------
def gap(d: pd.DataFrame, col: str = "grade_v0", value: str = "eb", weights: dict | None = None) -> float:
    """mean(value | D) - mean(value | A), computed **within each venue** and averaged.

    ``weights`` = {venue: weight}, fixed before resampling (share of the focus
    test set). Pooling venues directly would turn any venue-level difference
    into a fake "grade effect", because D is mostly one venue and A the other
    (review finding 3). One venue -> the plain D - A.
    """
    if weights is None or len(weights) <= 1:
        a, z = d.loc[d[col] == "A", value], d.loc[d[col] == "D", value]
        return float(z.mean() - a.mean()) if len(a) and len(z) else float("nan")
    num = den = 0.0
    for v, w in weights.items():
        x = gap(d[d["venue"] == v], col, value)
        if np.isfinite(x):
            num, den = num + w * x, den + w
    return num / den if den else float("nan")


def matched_gap(d: pd.DataFrame, col: str = "grade_v0", weights: dict | None = None) -> float:
    """Price-matched Brier gap (H1b), within venue and averaged like ``gap``."""
    if weights is None or len(weights) <= 1:
        return price_matched_gap(d, col)
    num = den = 0.0
    for v, w in weights.items():
        x = price_matched_gap(d[d["venue"] == v], col)
        if np.isfinite(x):
            num, den = num + w * x, den + w
    return num / den if den else float("nan")


def slope_gap(d: pd.DataFrame, col: str = "grade_v0", weights: dict | None = None) -> float:
    """Calibration slope of A minus slope of D (positive = D noisier), within venue."""
    if weights is not None and len(weights) > 1:
        num = den = 0.0
        for v, w in weights.items():
            x = slope_gap(d[d["venue"] == v], col)
            if np.isfinite(x):
                num, den = num + w * x, den + w
        return num / den if den else float("nan")
    a, z = d[d[col] == "A"], d[d[col] == "D"]
    if len(a) < 20 or len(z) < 20 or a.y.nunique() < 2 or z.y.nunique() < 2:
        return float("nan")
    return calibration_slope(a.price, a.y)[1] - calibration_slope(z.price, z.y)[1]


def by_grade(d: pd.DataFrame, col: str, n_boot: int = 2000) -> list[dict]:
    out = []
    for g in GRADES:
        s = d[d[col] == g]
        if len(s) < 5:
            out.append({"grade": g, "n": int(len(s))})
            continue
        bs = cluster_bootstrap(s, "cluster", lambda x: x["eb"].mean(), n_boot=n_boot, seed=1)
        slope = calibration_slope(s.price, s.y)[1] if s.y.nunique() == 2 and len(s) >= 20 else None
        out.append({"grade": g, "n": int(len(s)), "events": int(s.cluster.nunique()),
                    "mean_excess_brier": bs["estimate"], "ci": bs["ci"], "brier": float(s.brier.mean()),
                    "calibration_slope": slope, "median_dollar_volume": float(s.dollar_volume.median())})
    return out


def _hyp(hid, title, bs, plain, passed, extra=None):
    # Minimum detectable effect (80% power, 5% two-sided): about 2.8 standard
    # errors, with the SE read off the bootstrap CI. A result that "fails" with
    # an MDE larger than any plausible effect means "not enough data", not "no effect".
    se = (bs["ci"][1] - bs["ci"][0]) / (2 * 1.96)
    d = {"id": hid, "title": title, "estimate": bs["estimate"], "ci": bs["ci"], "passed": bool(passed),
         "plain": plain, "mde": float(2.8 * se)}
    if extra:
        d.update(extra)
    return d


# ---------------------------------------------------------------------------
# 3. Evaluate
# ---------------------------------------------------------------------------
def evaluate(df: pd.DataFrame, n_boot: int = 5000, n_perm: int = 1000, seed: int = 0, log=print) -> tuple[dict, dict]:
    """Returns (results for the report, frozen models for the API)."""
    t0 = time.time()
    df = eligible(df)
    train, test = split(df)
    for d in (train, test):
        d["eb"] = excess_brier(d.price, d.y)
        d["brier"] = brier(d.price, d.y)

    v0, vol = GradeV0().fit(train), VolumeOnly().fit(train)
    v1 = GradeV1().fit(train)
    for name, g in (("grade_v0", v0), ("volume_only", vol), ("grade_v1", v1)):
        train[name] = g.grade(train)
        test[name] = g.grade(test)
    test["score_v0"] = v0.score(test)

    focus = test[test.category.isin(FOCUS)].reset_index(drop=True)
    log(f"eligible={len(df)} train={len(train)} test={len(test)} focus_test={len(focus)} "
        f"({time.time()-t0:.0f}s)")

    # Venue weights for every D - A comparison: each venue's share of the focus
    # test set, fixed here (before any resampling, and without outcomes).
    W = (focus["venue"].value_counts(normalize=True)).to_dict()
    # H1: D - A excess Brier, grade v0 (within venue, averaged with W).
    h1 = cluster_bootstrap(focus, "cluster", lambda d: gap(d, weights=W), n_boot=n_boot, seed=seed)
    # H1b: price-matched Brier gap.
    h1b = cluster_bootstrap(focus, "cluster", lambda d: matched_gap(d, "grade_v0", W), n_boot=n_boot, seed=seed)
    # H1c: calibration-slope gap (slower: fewer draws).
    h1c = cluster_bootstrap(focus, "cluster", lambda d: slope_gap(d, weights=W), n_boot=min(n_boot, 1000), seed=seed)
    # H2: v0 gap minus volume-only gap, from the SAME resamples.
    h2 = cluster_bootstrap(focus, "cluster", lambda d: gap(d, weights=W) - gap(d, "volume_only", weights=W),
                           n_boot=n_boot, seed=seed)
    log(f"bootstraps done ({time.time()-t0:.0f}s)")

    # H3: permutation test, grades shuffled within venue.
    rng = np.random.default_rng(seed)
    grades = focus["grade_v0"].values
    eb = focus["eb"].values
    # Shuffle grades only WITHIN each (venue, cluster) block. A shock shared by
    # a whole day (election night) then hits real and shuffled grades alike,
    # so it cannot create a fake effect; the first version shuffled across the
    # whole venue and rejected 7% of true nulls at 5% (review finding 5).
    blocks = [ix for _, ix in focus.groupby(["venue", "cluster"]).indices.items() if len(ix) > 1]
    vmask = {v: (focus.venue.values == v) for v in W}

    def wgap(gr):
        num = den = 0.0
        for v, w in W.items():
            m = vmask[v]
            a, z = eb[m & (gr == "A")], eb[m & (gr == "D")]
            if len(a) and len(z):
                num, den = num + w * (z.mean() - a.mean()), den + w
        return num / den if den else np.nan

    null = []
    for _ in range(n_perm):
        sh = grades.copy()
        for ix in blocks:
            sh[ix] = rng.permutation(sh[ix])
        null.append(wgap(sh))
    null = np.array([x for x in null if np.isfinite(x)])
    obs = gap(focus, weights=W)
    p_perm = float((np.sum(null >= obs) + 1) / (len(null) + 1))
    counts, edges = np.histogram(null, bins=30)

    # H4: conformal move interval per grade (train residuals -> test coverage).
    def resid(d):
        return (d.price_next - d.price).abs()
    trn = train.dropna(subset=["price_next"])
    conf = MondrianConformal(0.10).fit(resid(trn), trn.grade_v0)
    tst = focus.dropna(subset=["price_next"])
    cov = []
    for g in GRADES:
        s = tst[tst.grade_v0 == g]
        if not len(s):
            continue
        q = conf.q.get(g, np.inf)
        hit = int((resid(s) <= q).sum())
        cov.append({"grade": g, "target": 0.9, "coverage": hit / len(s),
                    # Wilson 95% interval: with ~100 markets per grade, coverage alone
                    # moves +-3 points by chance (review finding 10).
                    "coverage_ci": list(wilson_interval(hit, len(s), 0.95)),
                    "mean_width": float(np.mean([min(1, p + q) - max(0, p - q) for p in s.price])),
                    "half_width": q, "n": int(len(s))})
    h4_pass = all(0.87 <= c["coverage"] <= 0.93 for c in cov) and \
        (cov[0]["half_width"] < cov[-1]["half_width"] if len(cov) == 4 else False)

    bands = CalibrationBands().fit(train.price, train.y, train.grade_v0)

    def fmt(x):
        return f"{x:+.4f}"

    hyps = [
        _hyp("H1", "Grade-D markets end up further from the truth than grade-A (excess Brier, D − A)", h1,
             f"After adjusting for price, grade-D markets scored {fmt(h1['estimate'])} worse than grade-A "
             f"(95% CI {fmt(h1['ci'][0])} to {fmt(h1['ci'][1])}).", h1["ci"][0] > 0),
        _hyp("H1b", "Same check at the same displayed price (price-matched Brier gap, D − A)", h1b,
             f"At the same displayed price, grade-D markets had Brier scores {fmt(h1b['estimate'])} higher "
             f"(95% CI {fmt(h1b['ci'][0])} to {fmt(h1b['ci'][1])}).", h1b["ci"][0] > 0),
        _hyp("H1c", "Grade-D prices are noisier (calibration slope A − D)", h1c,
             f"Calibration slope of A minus D = {h1c['estimate']:+.2f} (95% CI {h1c['ci'][0]:+.2f} to "
             f"{h1c['ci'][1]:+.2f}); positive means D prices are too extreme/noisy.",
             np.isfinite(h1c["ci"][0]) and h1c["ci"][0] > 0),
        _hyp("H2", "The grade beats a volume-only check", h2,
             f"Grade v0's D − A gap exceeds the volume-only gap by {fmt(h2['estimate'])} "
             f"(95% CI {fmt(h2['ci'][0])} to {fmt(h2['ci'][1])}).", h2["ci"][0] > 0),
        {"id": "H3", "title": "The gap beats random grades (permutation test)", "estimate": obs,
         "ci": [float(np.quantile(null, 0.025)), float(np.quantile(null, 0.975))],
         "passed": bool(obs > np.quantile(null, 0.95)), "p_value": p_perm,
         "plain": f"Shuffling grades at random gave a gap above the real one in {p_perm:.1%} of 1,000 tries."},
        {"id": "H4", "title": "90% move intervals cover ~90% in every grade and are wider for D",
         "estimate": float(np.mean([c["coverage"] for c in cov])) if cov else float("nan"),
         "ci": [min(c["coverage"] for c in cov), max(c["coverage"] for c in cov)] if cov else [np.nan, np.nan],
         "passed": bool(h4_pass),
         "plain": "Coverage by grade: " + ", ".join(f"{c['grade']} {c['coverage']:.0%}" for c in cov) +
                  "; half-widths: " + ", ".join(f"{c['grade']} ±{c['half_width']:.2f}" for c in cov) + "."},
    ]

    by_cat = []
    for cat in ("politics", "macro", "other"):
        s = test[test.category == cat]
        if len(s) < 40:
            by_cat.append({"category": cat, "n": int(len(s))})
            continue
        Wc = s["venue"].value_counts(normalize=True).to_dict()
        b = cluster_bootstrap(s, "cluster", lambda d: gap(d, weights=Wc), n_boot=2000, seed=seed)
        bm = cluster_bootstrap(s, "cluster", lambda d: matched_gap(d, "grade_v0", Wc), n_boot=2000, seed=seed)
        by_cat.append({"category": cat, "n": int(len(s)), "events": int(s.cluster.nunique()),
                       "gap_D_minus_A": b["estimate"], "ci": b["ci"],
                       "matched_gap": bm["estimate"], "matched_ci": bm["ci"]})
    by_venue = []
    for v in ("kalshi", "polymarket"):
        s = focus[focus.venue == v]
        if len(s) < 40:
            by_venue.append({"venue": v, "n": int(len(s))})
            continue
        b = cluster_bootstrap(s, "cluster", lambda d: gap(d), n_boot=2000, seed=seed)
        bm = cluster_bootstrap(s, "cluster", lambda d: price_matched_gap(d, "grade_v0"), n_boot=2000, seed=seed)
        by_venue.append({"venue": v, "n": int(len(s)), "events": int(s.cluster.nunique()),
                         "gap_D_minus_A": b["estimate"], "ci": b["ci"],
                         "matched_gap": bm["estimate"], "matched_ci": bm["ci"]})

    # Robustness: Kalshi mid instead of last trade.
    km = focus[(focus.venue == "kalshi") & focus.mid.between(P_MIN, P_MAX)].copy()
    robust = {}
    if len(km) >= 40:
        km["eb"] = excess_brier(km.mid, km.y)
        b = cluster_bootstrap(km, "cluster", lambda d: gap(d), n_boot=2000, seed=seed)
        robust["kalshi_mid_price"] = {"n": int(len(km)), "gap_D_minus_A": b["estimate"], "ci": b["ci"]}

    # Sensitivity (review finding 4): drop the US election nights, the biggest
    # single shared shock, and recompute H1/H1b.
    nights = {"day:2026-11-03", "day:2026-11-04", "day:2024-11-05", "day:2024-11-06"}
    ne = focus[~focus.cluster.isin(nights)]
    if len(ne) >= 40:
        Wn = ne["venue"].value_counts(normalize=True).to_dict()
        b = cluster_bootstrap(ne, "cluster", lambda d: gap(d, weights=Wn), n_boot=2000, seed=seed)
        bm = cluster_bootstrap(ne, "cluster", lambda d: matched_gap(d, "grade_v0", Wn), n_boot=2000, seed=seed)
        robust["without_election_nights"] = {"n": int(len(ne)), "gap_D_minus_A": b["estimate"], "ci": b["ci"],
                                             "matched_gap": bm["estimate"], "matched_ci": bm["ci"]}
    # Sensitivity: markets that did not close early only.
    if "closed_early" in focus:
        oc = focus[~focus.closed_early]
        if len(oc) >= 40:
            Wo = oc["venue"].value_counts(normalize=True).to_dict()
            b = cluster_bootstrap(oc, "cluster", lambda d: gap(d, weights=Wo), n_boot=2000, seed=seed)
            robust["not_closed_early"] = {"n": int(len(oc)), "gap_D_minus_A": b["estimate"], "ci": b["ci"]}

    # Which inputs matter: Spearman correlation of each feature with squared error, test set.
    feat_corr = {}
    for f in ["log_dollar_volume", "log_trades", "log_staleness", "log_amihud", "roll_spread",
              "quoted_spread", "concentration", "washlike_share", "thin_hours_share", "volatility"]:
        s = focus[[f, "eb"]].replace([np.inf, -np.inf], np.nan).dropna()
        if len(s) > 50:
            feat_corr[f] = {"spearman_with_excess_brier": float(s[f].corr(s["eb"], method="spearman")),
                            "n": int(len(s))}

    results = {
        "status": "final", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "preregistration": "docs/PREREGISTRATION.md",
        "n_markets": {"eligible": int(len(df)), "train": int(len(train)), "test": int(len(test)),
                      "focus_test": int(len(focus)), "focus_test_events": int(focus.cluster.nunique()), "focus_test_market_events": int(focus.event.nunique()) if "event" in focus else None,
                      "by_venue": {v: int((test.venue == v).sum()) for v in ("kalshi", "polymarket")}},
        "hypotheses": hyps,
        "by_grade": {k: by_grade(focus, k) for k in ("grade_v0", "volume_only", "grade_v1")},
        "permutation": {"observed": obs, "p_value": p_perm,
                        "null_hist": {"edges": edges.tolist(), "counts": counts.tolist()}},
        "reliability": [{"grade": g, "bins": reliability_bins(focus[focus.grade_v0 == g].price,
                                                              focus[focus.grade_v0 == g].y, bins=5)}
                        for g in GRADES],
        "coverage": cov, "by_category": by_cat, "by_venue": by_venue, "robustness": robust,
        "feature_correlations": feat_corr,
        "notes": [
            "Aggregate statistics only; raw Kalshi data is not stored in the repo (docs/DATA_POLICY.md).",
            "Bootstrap CIs resample whole days (clusters = calendar day of the scheduled close), because markets resolving the same day share shocks (D6).",
            "Excess Brier rewards timid prices (deviation D2), so H1b and H1c are reported next to H1.",
        ],
        "runtime_s": round(time.time() - t0, 1),
    }
    # Exploratory (NOT pre-registered; added after the attack lab): do markets
    # that trip a manipulation flag end up less accurate at the same price?
    exploratory = {}
    if all(k in train for k in SIGNALS):
        thresholds = fit_thresholds(train)
        flagged = any_flag(focus, thresholds)
        f2 = focus.assign(flag=np.where(flagged, "D", "A"))      # reuse the D-vs-A helpers
        exploratory["flags"] = {"n_flagged": int(flagged.sum()), "n": int(len(focus)), "thresholds": thresholds,
                                "note": "exploratory: flags were designed after the plan was registered; "
                                        "too few flagged markets for a gap estimate (need 20)"}
        if flagged.sum() >= 20 and (~flagged).sum() >= 20:
            b = cluster_bootstrap(f2, "cluster", lambda d: matched_gap(d, "flag", W), n_boot=2000, seed=seed)
            exploratory["flags"] = {"n_flagged": int(flagged.sum()), "n": int(len(focus)),
                                    "matched_gap_flagged_minus_clean": b["estimate"], "ci": b["ci"],
                                    "note": "exploratory: flags were designed after the plan was registered"}
    else:
        thresholds = {}
    results["exploratory"] = exploratory
    models = {"flag_thresholds": thresholds, "grade_v0": v0.to_dict(), "volume_only_cuts": vol.cuts, "conformal": conf.to_dict(),
              "bands": bands.to_dict(), "trained_on": {"n": int(len(train)),
                                                         "close_max": float(train.close.max())}}
    return results, models


def write(results: dict, models: dict, reports: Path = Path("reports"), models_dir: Path = Path("models")):
    reports.mkdir(exist_ok=True)
    models_dir.mkdir(exist_ok=True)
    (reports / "phase0_results.json").write_text(jsonsafe.dumps(results, indent=2))  # browser-safe: NaN -> null
    (models_dir / "grade_v0.json").write_text(json.dumps(models, indent=2, default=float))


# ---------------------------------------------------------------------------
# 4. Frozen model on a new dataset (e.g. the 2024 election, deviation D1)
# ---------------------------------------------------------------------------
def evaluate_frozen(df: pd.DataFrame, models: dict, n_boot: int = 2000, seed: int = 0) -> dict:
    """Apply the saved Phase 0 grade WITHOUT refitting and re-run H1/H1b/H1c/H4.

    ``models`` is the dict written to models/grade_v0.json. Nothing here
    looks at outcomes before grading, so this is a clean out-of-sample test.
    Grade cuts are the original per-venue quartiles, so grade shares need not
    be 25% each on the new data; the report shows the counts.
    """
    df = eligible(df).copy()
    df["eb"], df["brier"] = excess_brier(df.price, df.y), brier(df.price, df.y)
    v0 = GradeV0.from_dict(models["grade_v0"])
    df["grade_v0"] = v0.grade(df)
    W = df["venue"].value_counts(normalize=True).to_dict()
    h1 = cluster_bootstrap(df, "cluster", lambda d: gap(d, weights=W), n_boot=n_boot, seed=seed)
    h1b = cluster_bootstrap(df, "cluster", lambda d: matched_gap(d, "grade_v0", W), n_boot=n_boot, seed=seed)
    h1c = cluster_bootstrap(df, "cluster", lambda d: slope_gap(d, weights=W), n_boot=min(n_boot, 1000), seed=seed)
    conf = MondrianConformal.from_dict(models["conformal"])
    cov = []
    s_all = df.dropna(subset=["price_next"])
    for g in GRADES:
        s = s_all[s_all.grade_v0 == g]
        if len(s):
            q = conf.q.get(g, np.inf)
            cov.append({"grade": g, "coverage": float(((s.price_next - s.price).abs() <= q).mean()),
                        "half_width": q, "n": int(len(s))})
    return {
        "n": int(len(df)), "events": int(df.cluster.nunique()),
        "grade_counts": {g: int((df.grade_v0 == g).sum()) for g in GRADES},
        "hypotheses": [
            _hyp("H1", "D − A excess Brier (frozen grade)", h1, "", h1["ci"][0] > 0),
            _hyp("H1b", "D − A Brier at the same price (frozen grade)", h1b, "", h1b["ci"][0] > 0),
            _hyp("H1c", "Calibration slope A − D (frozen grade)", h1c, "",
                 bool(np.isfinite(h1c["ci"][0]) and h1c["ci"][0] > 0)),
        ],
        "by_grade": by_grade(df, "grade_v0", n_boot=min(n_boot, 1000)),
        "coverage": cov,
    }
