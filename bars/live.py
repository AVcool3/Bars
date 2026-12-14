"""Build the RELIABILITY response for a live market: price, grade, error bars, sources.

This is the engine behind ``GET /v1/reliability``. It is written so every
network call goes through a small ``Fetchers`` object; the API passes real
fetchers, the tests pass fakes. That keeps the tests offline and fast, and
means the exact same grading code runs in the backtest, the API and the tests.

Flow for one request:
1. fetch the last 7 days of trades (+ hourly candles on Kalshi)
2. ``snapshot_features`` at "now"  (same function as the Phase 0 backtest)
3. GradeV0 score -> A/B/C/D using the quartile cuts learned in Phase 0
4. error bars: (a) calibration band = how often markets with this grade and
   price actually resolved YES; (b) 24h move interval = conformal interval
   for where the price will be in a day
5. other sources (matched venues, options-implied) -> consensus + disagreement
6. warnings: anything a reader should know (stale, thin, model missing, ...)

The output shape matches ``frontend/public/data/examples.json`` exactly, so
the React ``<OddsBars>`` component can render it with no changes.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from .features import snapshot_features
from .flags import flag_features, warnings_for
from .grade import GradeV0
from .metrics.conformal import CalibrationBands, MondrianConformal
from .metrics.consensus import disagreement, logit_pool

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "grade_v0.json"

# How much each kind of source counts in the consensus. A venue's weight is
# also scaled by its grade, so a D-grade price counts for little.
KIND_WEIGHT = {"venue": 1.0, "options-implied": 0.8, "forecast": 0.6}
GRADE_WEIGHT = {"A": 1.0, "B": 0.75, "C": 0.5, "D": 0.25, None: 0.4}


@dataclass
class Fetchers:
    """Everything the service needs from the outside world. Swap for fakes in tests.

    trades(venue, id, since_ts) -> DataFrame[ts, price, size, side, (wallet, usd)]
    candles(venue, id, since_ts) -> DataFrame[ts, bid, ask, volume] or None
    market(venue, id) -> dict with at least {title, close_time, category}
    sources(venue, id, market) -> list of extra source dicts (other venues, options)
    """
    trades: Callable
    market: Callable
    candles: Callable = lambda venue, id, since: None
    sources: Callable = lambda venue, id, market: []


@dataclass
class Models:
    grade: GradeV0 | None = None
    bands: CalibrationBands | None = None
    move: MondrianConformal | None = None
    meta: dict = field(default_factory=dict)
    flag_thresholds: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> "Models":
        """Load the Phase 0 model file. Missing file -> an empty model (grades become null)."""
        if not Path(path).exists():
            return cls()
        d = json.loads(Path(path).read_text())
        return cls(GradeV0.from_dict(d["grade_v0"]),
                   CalibrationBands.from_dict(d["bands"]) if "bands" in d else None,
                   MondrianConformal.from_dict(d["conformal"]) if "conformal" in d else None,
                   d.get("trained_on", {}), d.get("flag_thresholds", {}))


def _clean(x):
    """JSON-safe numbers: NaN/inf -> None, numpy -> python."""
    if x is None:
        return None
    if isinstance(x, (np.floating, float)):
        return float(x) if np.isfinite(x) else None
    if isinstance(x, np.integer):
        return int(x)
    return x


def reliability(venue: str, market_id: str, fetch: Fetchers, models: Models,
                now: float | None = None) -> dict:
    now = time.time() if now is None else now
    warnings: list[str] = []
    m = fetch.market(venue, market_id) or {}
    trades = fetch.trades(venue, market_id, now - 7 * 86400)
    candles = fetch.candles(venue, market_id, now - 7 * 86400)
    f = snapshot_features(trades, now, venue, candles)
    price = f["price"]
    if not np.isfinite(price) and m.get("price") is not None:
        price = float(m["price"])        # no trade in 7 days: fall back to the venue's quote
        warnings.append("no trades in the last 7 days; price is the venue's quote")

    grade = score = None
    contributions = {}
    if models.grade is None:
        warnings.append("grade model not trained yet (run scripts/run_phase0.py)")
    elif venue not in models.grade.stats:
        warnings.append(f"no grade model for venue '{venue}'")
    else:
        row = pd.DataFrame([{**f, "venue": venue}])
        score = float(models.grade.score(row)[0])
        grade = str(models.grade.grade(row)[0])
        contributions = models.grade.contributions({**f, "venue": venue})

    band = models.bands.interval(price, grade) if (models.bands and grade and np.isfinite(price)) else None
    move = list(models.move.interval(price, grade)) if (models.move and grade and np.isfinite(price)) else None
    if band and band["pooled"]:
        warnings.append("few past markets with this grade at this price; band uses all grades")

    if f["hours_since_last_trade"] > 24:
        warnings.append(f"last trade {f['hours_since_last_trade']:.0f} h ago")
    if f["n_trades"] < 5:
        warnings.append("fewer than 5 trades in 7 days")
    if np.isfinite(f.get("top5_wallet_share", np.nan)) and f["top5_wallet_share"] > 0.8:
        warnings.append("over 80% of volume from 5 wallets")
    # Manipulation signals from the attack lab (bars/flags.py): warnings, not grade inputs.
    flagf = flag_features(trades, now)
    warnings += warnings_for(flagf, models.flag_thresholds, venue)

    # --- sources: this market first, then independent ones -----------------
    sources = [{"name": venue.capitalize(), "kind": "venue", "price": _clean(price),
                "interval": band["interval"] if band else None, "grade": grade,
                "weight": None, "note": "this market"}]
    for s in fetch.sources(venue, market_id, m) or []:
        sources.append(s)
    for s in sources:
        if s.get("weight") is None:
            s["weight"] = KIND_WEIGHT.get(s["kind"], 0.5) * GRADE_WEIGHT.get(s.get("grade"), 0.4)
    usable = [s for s in sources if s.get("price") is not None and 0 < s["price"] < 1]
    total = sum(s["weight"] for s in usable) or 1.0
    for s in sources:
        s["weight"] = round(s["weight"] / total, 3)
    consensus = logit_pool([s["price"] for s in usable], [s["weight"] for s in usable]) if len(usable) > 1 else None
    dis = disagreement([s["price"] for s in usable], [s["weight"] for s in usable])

    return {
        "market": {"venue": venue, "id": market_id, "title": m.get("title"),
                   "close_time": m.get("close_time"), "category": m.get("category")},
        "price": _clean(price),
        "grade": grade,
        "score": _clean(score),
        "interval_90": band["interval"] if band else None,
        "band_observed": _clean(band["observed"]) if band else None,
        "band_n": band["n"] if band else None,
        "move_interval_24h": move,
        "features": {k: _clean(f[k]) for k in (
            "dollar_volume", "n_trades", "hours_since_last_trade", "amihud", "roll_spread",
            "quoted_spread", "top5_wallet_share", "washlike_share", "thin_hours_share")},
        "flags": {k: _clean(v) for k, v in flagf.items()},
        "why": {k: round(v, 2) for k, v in sorted(contributions.items(), key=lambda kv: kv[1])},
        "sources": sources,
        "consensus": _clean(consensus),
        "disagreement": {"value": _clean(dis["value"]), "level": dis["level"]},
        "as_of": pd.Timestamp(now, unit="s", tz="UTC").isoformat(),
        "model": models.meta or None,
        "warnings": warnings,
    }
