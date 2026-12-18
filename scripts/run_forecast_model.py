"""Study 3 runner: train a model to adjust market prices, then test it once.

Plan: docs/PREREG_MODEL.md. Three steps, in this order:

    python scripts/run_forecast_model.py dev       # walk-forward on 2025-Q1 2026 only; picks M
    python scripts/run_forecast_model.py freeze    # refit M on the whole training window, fingerprint it
    python scripts/run_forecast_model.py confirm   # score the Apr-Dec 2026 holdout ONCE

Outputs:
    reports/forecast_dev.json          every candidate's walk-forward scores + the pick
    models/forecast_m.pkl              the frozen model M and baseline B1
    reports/forecast_m.sha256          fingerprint of code + model + choice
    reports/forecast_holdout.json      the one-time test, and reports/FORECAST_MODEL.md

`confirm` refuses to run if the fingerprint does not match or if it already ran.
"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bars import forecast_model as F  # noqa: E402
from bars.metrics.calibration import cluster_bootstrap  # noqa: E402

DEV = ROOT / "reports" / "forecast_dev.json"
MODEL = ROOT / "models" / "forecast_m.pkl"
SHA = ROOT / "reports" / "forecast_m.sha256"
HOLD = ROOT / "reports" / "forecast_holdout.json"
REPORT = ROOT / "reports" / "FORECAST_MODEL.md"
FROZEN = [ROOT / "bars" / "forecast_model.py", ROOT / "bars" / "phase0.py", DEV, MODEL]


def dev(data_dir: Path = ROOT / "data", out: Path = DEV) -> dict:
    """Walk-forward every candidate in F.GRID on the training window; pick the best."""
    train, _ = F.load_windows(data_dir)  # the holdout is loaded but never touched here
    rows = []
    for params in F.GRID:
        folds = F.walk_forward(train, params)
        rows.append({"params": params, "folds": folds,
                     "mean_gain_vs_recal": float(np.mean([f["gain_vs_recal"] for f in folds])),
                     "mean_gain_vs_market": float(np.mean([f["gain_vs_market"] for f in folds]))})
        print(params, round(rows[-1]["mean_gain_vs_recal"], 5))
    best = max(rows, key=lambda r: r["mean_gain_vs_recal"])  # max() keeps the first on ties
    res = {"n_train": len(train), "candidates": rows, "chosen": best["params"],
           "chosen_mean_gain_vs_recal": best["mean_gain_vs_recal"],
           "any_beats_recal": best["mean_gain_vs_recal"] > 0}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(F.dumps(res))
    return res


def freeze(data_dir: Path = ROOT / "data") -> str:
    """Refit the chosen M and baseline B1 on the whole training window; fingerprint everything."""
    import json
    choice = json.loads(DEV.read_text())["chosen"]
    train, _ = F.load_windows(data_dir)
    m, rec = F.Model(choice).fit(train), F.Recal().fit(train)
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    MODEL.write_bytes(pickle.dumps({"model": m, "recal": rec, "params": choice}))
    sha = F.fingerprint(FROZEN)
    SHA.write_text(sha + "\n")
    return sha


def _stat(col_a: str, col_b: str):
    """Bootstrap statistic: mean[BS(a) - BS(b)] on a resampled frame."""
    return lambda d: F.brier_gain(d[col_a], d[col_b], d["y"])


def confirm(data_dir: Path = ROOT / "data", guard: bool = True) -> dict:
    """Score the holdout once (§5)."""
    if guard:
        if HOLD.exists():
            raise SystemExit("The holdout was already scored; the plan allows one run.")
        if not SHA.exists() or SHA.read_text().strip() != F.fingerprint(FROZEN):
            raise SystemExit("Fingerprint mismatch: code, choice or model changed after freezing.")
    saved = pickle.loads(MODEL.read_bytes())
    _, hold = F.load_windows(data_dir)
    d = hold[["venue", "category", "cluster", "price", "y"]].copy()
    d["m"], d["recal"] = saved["model"].predict(hold), saved["recal"].predict(hold)

    h1 = cluster_bootstrap(d, "cluster", _stat("recal", "m"), n_boot=5000, seed=0)
    h2 = cluster_bootstrap(d, "cluster", _stat("price", "m"), n_boot=5000, seed=0)
    recal_vs_mkt = cluster_bootstrap(d, "cluster", _stat("price", "recal"), n_boot=5000, seed=0)
    pick = lambda r: {"estimate": r["estimate"], "ci95": list(r["ci"])}  # noqa: E731
    by = {}
    for key in ("venue", "category"):
        for v, g in d.groupby(key):
            by[f"{key}={v}"] = {"n": len(g), "gain_vs_recal": F.brier_gain(g.recal, g.m, g.y),
                                "gain_vs_market": F.brier_gain(g.price, g.m, g.y)}
    # Calibration table: in each tenth of the model's forecast, average forecast vs how often YES happened.
    bins = pd.cut(d.m, np.linspace(0, 1, 11), include_lowest=True)
    cal = [{"bin": str(b), "n": len(g), "mean_forecast": float(g.m.mean()), "yes_rate": float(g.y.mean())}
           for b, g in d.groupby(bins, observed=True)]
    res = {
        "n": len(d), "days": int(d.cluster.nunique()), "model": saved["params"],
        "H1_gain_vs_recal": pick(h1), "H2_gain_vs_market": pick(h2), "recal_vs_market": pick(recal_vs_mkt),
        "pass": bool(h1["ci"][0] > 0 and h2["ci"][0] > 0),
        "brier": {k: float(F.brier(d[k], d.y).mean()) for k in ("price", "recal", "m")},
        "log_loss": {k: F.log_loss(d[k], d.y) for k in ("price", "recal", "m")},
        "by_group": by, "calibration": cal,
    }
    HOLD.write_text(F.dumps(res))
    return res


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "dev":
        r = dev(); print("chosen", r["chosen"], "mean gain vs recal", r["chosen_mean_gain_vs_recal"])
    elif cmd == "freeze":
        print("fingerprint", freeze())
    elif cmd == "confirm":
        r = confirm(); print(F.dumps({k: v for k, v in r.items() if k not in ("calibration", "by_group")}))
    else:
        raise SystemExit(__doc__)
