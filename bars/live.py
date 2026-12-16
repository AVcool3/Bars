"""Build the RELIABILITY response for a live market: price, liquidity tier, sources.

This is the engine behind ``GET /v1/reliability`` (bars/api/app.py) and the
MCP tool ``check_odds`` (bars/mcp_server.py). Every network call goes through
a small ``Fetchers`` object; the API passes real fetchers, the tests pass
fakes. That keeps the tests offline and fast, and means the same feature code
runs in the backtest, the API and the tests.

What the product claims (and does not)
--------------------------------------
The A-D letter is a **liquidity tier**: a description of recent trading
activity (volume, trade count, staleness, price impact, spreads,
concentration). Three pre-registered tests found it does NOT predict which
prices turn out wrong, so nothing here uses it as an accuracy signal: it does
not weight the consensus and it does not pick the historical-frequency group.

Flow for one request
--------------------
1. fetch the market, the last 7 days of trades (+ hourly candles on Kalshi)
2. ``snapshot_features`` at "now" (same function as the Phase 0 backtest)
3. liquidity tier: GradeV0 score -> A/B/C/D using the Phase 0 quartile cuts,
   ONLY if the market has >= 5 trades and every input the model uses is
   present. Otherwise grade/score are null and a warning says why (the
   backtest fills gaps with training medians; live we refuse instead).
4. historical_frequency: how often past markets at about this price resolved
   YES (price bin only, all tiers pooled). Describes the group, not this
   market, and is NOT an error bar around the price.
5. move_interval_24h: conformal range for where the price may be in a day,
   or null (+ warning) when the model's cell is too small or the range is
   degenerate (>= 90 points wide). See bars/metrics/conformal.py for why the
   shipped model often gives 0-100%.
6. sources (this market + matched venues / options-implied): every usable
   price (strictly between 0 and 1) gets EQUAL weight -> consensus (log-odds
   pool) and disagreement (range = max - min). The result does not depend on
   which venue was queried.
7. warnings: anything a reader should know (stale, thin, no tier, ...).

Response contract (other components build against these exact keys)
--------------------------------------------------------------------
{
  "market": {"venue", "id", "title", "close_time", "category"},
  "price": float | null,
  "grade": "A".."D" | null,            # liquidity tier, descriptive only
  "grade_meaning": str,                # constant explanation of the letter
  "score": float | null,               # GradeV0 score behind the tier
  "historical_frequency": {"observed", "interval": [lo, hi], "n", "pooled", "note"} | null,
  "move_interval_24h": [lo, hi] | null,
  "features": {dollar_volume, n_trades, hours_since_last_trade, amihud, roll_spread,
               quoted_spread, top5_wallet_share, washlike_share, thin_hours_share},
  "flags": {...},                      # manipulation signals (bars/flags.py)
  "why": {feature: signed z-score},    # empty when there is no tier
  "sources": [{"name", "kind", "price", "interval", "grade", "weight", "note"}, ...],
  "consensus": {"price", "method", "n_sources"} | null,
  "disagreement": {"value", "level", "measure": "range"},
  "as_of": ISO time, "model": {...} | null, "warnings": [str, ...]
}
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from . import paths
from .features import snapshot_features
from .flags import flag_features, warnings_for
from .grade import GradeV0
from .metrics.conformal import CalibrationBands, MondrianConformal
from .metrics.consensus import disagreement, logit_pool

# Installed package copy if present, else the repo file (see bars/paths.py).
MODEL_PATH = paths.model_path("grade_v0.json")

# --- Tunable constants -----------------------------------------------------
# Fewer trades than this in 7 days -> no liquidity tier. Same threshold as the
# Phase 0 eligibility filter (bars/phase0.py MIN_TRADES): the tier cut points
# were learned only on markets with at least 5 trades, so placing a market
# with fewer trades among them would be extrapolation.
MIN_TRADES_FOR_TIER = 5

# The 24 h range is hidden when its conformal cell had fewer calibration
# markets than this, or when it is at least this wide (0.9 = 90 points).
# The Phase 0 conformal model was trained on |price at close - price 24 h before
# close|, i.e. mostly the jump to the OUTCOME, not a 24 h price move. Its 90%
# ranges averaged 72-86 points wide, so they are not usable error bars.
# Switched off until a model with a true 24 h-ahead target exists (docs/PIVOT.md).
MOVE_ENABLED = False
WARN_MOVE_DISABLED = ("next-day range not shown: the current model was trained on the price at close, "
                      "not a 24 h move, so its ranges are too wide to be useful")
MOVE_MIN_N = 50
MOVE_MAX_WIDTH = 0.9

# Fixed text returned with every response. Changing the wording here changes
# the API, the MCP tool and anything that displays it.
GRADE_MEANING = ("Liquidity tier: describes recent trading activity. Tested three times; "
                 "it did not predict which prices turn out wrong.")
CONSENSUS_METHOD = "equal-weight log-odds pool"
HISTORICAL_NOTE = ("How often past markets at about this price resolved YES. "
                   "Describes the group, not this market.")

# Warning strings that clients may match on; keep them stable.
WARN_NO_TIER = "not enough trading data to place this market in a liquidity tier"
WARN_NO_MOVE = "next-day range unavailable (too few past markets like this)"


@dataclass
class Fetchers:
    """Everything the service needs from the outside world. Swap for fakes in tests.

    trades(venue, id, since_ts) -> DataFrame[ts, price, size, side, (wallet, usd)]
    candles(venue, id, since_ts) -> DataFrame[ts, bid, ask, volume] or None
    market(venue, id) -> dict with at least {title, close_time, category}
    sources(venue, id, market) -> list of extra source dicts (other venues, options),
        each {name, kind, price, interval, grade, note}; any "weight" given is ignored.
    """
    trades: Callable
    market: Callable
    candles: Callable = lambda venue, id, since: None
    sources: Callable = lambda venue, id, market: []


@dataclass
class Models:
    """The frozen Phase 0 model file (models/grade_v0.json), split into parts.

    grade: GradeV0 (the liquidity tier); bands: CalibrationBands (historical
    frequency); move: MondrianConformal (24 h range); meta: what it was
    trained on; flag_thresholds: per-venue thresholds for bars/flags.py.
    """
    grade: GradeV0 | None = None
    bands: CalibrationBands | None = None
    move: MondrianConformal | None = None
    meta: dict = field(default_factory=dict)
    flag_thresholds: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> "Models":
        """Load the Phase 0 model file. Missing file -> an empty model (tiers become null)."""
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


def _usable(price) -> bool:
    """A source price counts toward consensus/disagreement only if strictly in (0, 1).

    0 and 1 are excluded because their log-odds are infinite (and a venue
    showing exactly 0 or 1 is usually settled or has an empty book).
    """
    try:
        return price is not None and 0.0 < float(price) < 1.0
    except (TypeError, ValueError):
        return False


def combine_sources(sources: list[dict]) -> tuple[list[dict], dict | None, dict]:
    """Equal-weight consensus and range-disagreement over a list of sources.

    Returns (sources with "weight" filled in, consensus or None, disagreement).
    Every usable source gets weight 1/n_usable; unusable ones get None. The
    prices are sorted before pooling so the result is bit-for-bit identical
    whatever order the sources arrive in (i.e. whichever venue was queried).
    """
    out = [dict(s) for s in sources]          # copy: never mutate the fetcher's dicts
    usable = [s for s in out if _usable(s.get("price"))]
    n = len(usable)
    for s in out:
        s["weight"] = (1.0 / n) if (n and _usable(s.get("price"))) else None
    prices = sorted(float(s["price"]) for s in usable)
    consensus = None
    if n >= 2:      # one source is not a consensus: it is just that source
        consensus = {"price": _clean(logit_pool(prices)), "method": CONSENSUS_METHOD, "n_sources": n}
    dis = disagreement(prices)
    # Round to 6 decimals only to hide float noise (0.07 not 0.07000000000000006).
    value = None if dis["value"] is None else round(dis["value"], 6)
    dis = {"value": _clean(value), "level": dis["level"], "measure": dis["measure"]}
    return out, consensus, dis


def _tier(f: dict, venue: str, models: Models, warnings: list[str]):
    """(grade, score, contributions) for the snapshot features, or Nones.

    Refuses (and appends a warning) rather than imputing: GradeV0.score fills
    missing inputs with training medians, which is fine for the backtest's
    group averages but would hand a single live market a tier built on
    numbers we never measured.
    """
    if models.grade is None:
        warnings.append("liquidity-tier model not trained yet (run scripts/run_phase0.py)")
        return None, None, {}
    if venue not in models.grade.stats:
        warnings.append(f"no liquidity-tier model for venue '{venue}'")
        return None, None, {}
    row = {**f, "venue": venue}
    n_trades = f.get("n_trades")
    too_few = n_trades is None or not np.isfinite(n_trades) or n_trades < MIN_TRADES_FOR_TIER
    if too_few or models.grade.missing_inputs(row):
        warnings.append(WARN_NO_TIER)
        return None, None, {}
    df = pd.DataFrame([row])
    score = float(models.grade.score(df)[0])
    grade = str(models.grade.grade(df)[0])
    return grade, score, models.grade.contributions(row)


def _historical_frequency(price, models: Models) -> dict | None:
    """How often past markets in the same price bin (all tiers) resolved YES."""
    if models.bands is None or price is None or not np.isfinite(price):
        return None
    b = models.bands.by_price(price)
    if b is None:
        return None
    return {"observed": _clean(b["observed"]), "interval": [_clean(v) for v in b["interval"]],
            "n": int(b["n"]), "pooled": bool(b["pooled"]), "note": HISTORICAL_NOTE}


def _move_range(price, grade, models: Models, warnings: list[str]) -> list[float] | None:
    """Conformal 24 h range [lo, hi], or None + warning when it would be meaningless.

    The conformal cells are per tier (the Phase 0 model was fitted that way),
    so a market without a tier has no cell and gets no range.
    """
    if not MOVE_ENABLED:
        warnings.append(WARN_MOVE_DISABLED)
        return None
    if models.move is None or price is None or not np.isfinite(price):
        return None
    iv = models.move.usable_interval(price, grade, min_n=MOVE_MIN_N, max_width=MOVE_MAX_WIDTH)
    if iv is None:
        warnings.append(WARN_NO_MOVE)
        return None
    return [round(float(iv[0]), 4), round(float(iv[1]), 4)]   # 4 decimals: hide float noise


def reliability(venue: str, market_id: str, fetch: Fetchers, models: Models,
                now: float | None = None) -> dict:
    """The full RELIABILITY object for one market (see the module docstring)."""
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

    # 1. Liquidity tier (descriptive) -------------------------------------
    grade, score, contributions = _tier(f, venue, models, warnings)

    # 2. Group statistics from past markets --------------------------------
    hist = _historical_frequency(price, models)
    move = _move_range(price, grade, models, warnings)

    # 3. Plain-language warnings about this market's tape -------------------
    stale = f["hours_since_last_trade"]
    if np.isfinite(stale) and stale > 24:
        warnings.append(f"last trade {stale:.0f} h ago")
    elif not np.isfinite(stale) and not any(w.startswith("no trades") for w in warnings):
        # No trade at all in the window (staleness is +inf): say so in words
        # instead of the old "last trade inf h ago".
        warnings.append("no trades in the last 7 days")
    if f["n_trades"] < 5:
        warnings.append("fewer than 5 trades in 7 days")
    if np.isfinite(f.get("top5_wallet_share", np.nan)) and f["top5_wallet_share"] > 0.8:
        warnings.append("over 80% of volume from 5 wallets")
    # Manipulation signals from the attack lab (bars/flags.py): warnings, not tier inputs.
    flagf = flag_features(trades, now)
    warnings += warnings_for(flagf, models.flag_thresholds, venue)

    # 4. Sources: this market first, then independent ones ------------------
    # "interval" for this market is null: the old value was the historical
    # frequency band, which is not a range around this price (see
    # historical_frequency). Matched venues carry their own bid/ask here.
    this = {"name": venue.capitalize(), "kind": "venue", "price": _clean(price),
            "interval": None, "grade": grade, "weight": None, "note": "this market"}
    sources, consensus, dis = combine_sources([this] + list(fetch.sources(venue, market_id, m) or []))

    return {
        "market": {"venue": venue, "id": market_id, "title": m.get("title"),
                   "close_time": m.get("close_time"), "category": m.get("category")},
        "price": _clean(price),
        "grade": grade,
        "grade_meaning": GRADE_MEANING,
        "score": _clean(score),
        "historical_frequency": hist,
        "move_interval_24h": move,
        "features": {k: _clean(f[k]) for k in (
            "dollar_volume", "n_trades", "hours_since_last_trade", "amihud", "roll_spread",
            "quoted_spread", "top5_wallet_share", "washlike_share", "thin_hours_share")},
        "flags": {k: _clean(v) for k, v in flagf.items()},
        "why": {k: round(v, 2) for k, v in sorted(contributions.items(), key=lambda kv: kv[1])},
        "sources": sources,
        "consensus": consensus,
        "disagreement": dis,
        "as_of": pd.Timestamp(now, unit="s", tz="UTC").isoformat(),
        "model": models.meta or None,
        "warnings": warnings,
    }
