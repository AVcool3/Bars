"""Deciding when two contracts on different venues are "the same question".

This is the hard, unglamorous part of multi-source bars. Two contracts are
only comparable if they settle on the same thing: same asset, same direction
(above/below), same strike and the same moment. Every contract is first
turned into a canonical ``EventSpec``; matching then compares specs with
written tolerances, and every difference that remains becomes a warning
shown to the user instead of being hidden.

Supported today:
* crypto price thresholds: Kalshi (KXBTCD/KXETHD), Gemini (prices-ladder), Deribit options
* Fed decisions: Kalshi KXFEDDECISION (Polymarket's Fed markets are mostly
  "how many cuts this year", which do **not** map to one meeting; we refuse
  to force a match there).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

STRIKE_TOL = 0.001      # strikes within 0.1% count as the same strike (with a warning if not equal).
                        # Venues list strikes ~0.2% apart, so anything wider would match the neighbour.
TIME_TOL_S = 3600       # settlement times within 1 hour count as the same moment


@dataclass
class EventSpec:
    kind: str                       # "price_above" | "fed_decision"
    asset: str | None = None        # "BTC", "ETH", "FED"
    strike: float | None = None     # price level, or bps change for the Fed
    settle_ts: float | None = None  # unix seconds when the outcome is measured
    index: str | None = None        # the price index used to settle, e.g. "CF BRTI"
    extra: dict = field(default_factory=dict)


def _ts(s) -> float | None:
    return None if not s else float(pd.Timestamp(s).timestamp())


def from_kalshi(m: dict) -> EventSpec | None:
    """Kalshi market JSON -> spec. Uses the structured strike fields, not the title."""
    t = m.get("ticker", "")
    if t.startswith(("KXBTCD-", "KXETHD-")) and m.get("strike_type") == "greater":
        return EventSpec("price_above", "BTC" if t.startswith("KXBTC") else "ETH",
                         float(m["floor_strike"]), _ts(m.get("close_time")), index="CF Benchmarks RTI")
    if t.startswith("KXFEDDECISION-"):
        # e.g. KXFEDDECISION-27JAN-C25 = cut 25 bps; -H0 = hold; -H25 = hike 25 bps
        code = t.rsplit("-", 1)[-1]
        mm = re.fullmatch(r"([CH])(\d+)", code)
        if not mm:
            return None
        bps = int(mm.group(2)) * (-1 if mm.group(1) == "C" else 1)
        return EventSpec("fed_decision", "FED", float(bps), _ts(m.get("close_time")),
                         extra={"meeting": t.split("-")[1]})
    return None


def from_gemini(event: dict, contract: dict) -> EventSpec | None:
    """Gemini prediction-market contract -> spec (crypto price ladders only)."""
    st = contract.get("strike") or {}
    if st.get("type") != "above" or event.get("category") != "Crypto":
        return None
    title = (event.get("title") or "").upper()
    asset = "BTC" if title.startswith(("BTC", "BITCOIN")) else "ETH" if title.startswith(("ETH", "ETHER")) else None
    if not asset:
        return None
    return EventSpec("price_above", asset, float(st["value"]),
                     _ts(contract.get("expiryDate") or event.get("expiryDate")),
                     index=(event.get("sourceDetails") or {}).get("index"))


def compare(a: EventSpec, b: EventSpec) -> dict:
    """Are a and b the same question? Returns {match: exact|near|none, warnings: [...]}."""
    if a.kind != b.kind or a.asset != b.asset:
        return {"match": "none", "warnings": ["different question"]}
    warnings = []
    if a.strike is not None and b.strike is not None and a.strike != b.strike:
        rel = abs(a.strike - b.strike) / max(abs(a.strike), 1e-9)
        if a.kind == "fed_decision" or rel > STRIKE_TOL:
            return {"match": "none", "warnings": ["different strike"]}
        if rel > 1e-4:   # Kalshi writes $47,750 as 47749.99: treat a cent's difference as equal
            warnings.append(f"strikes differ by {rel:.2%}")
    if a.settle_ts and b.settle_ts and abs(a.settle_ts - b.settle_ts) > 0:
        dt = abs(a.settle_ts - b.settle_ts)
        if dt > TIME_TOL_S:
            return {"match": "none", "warnings": ["different settlement time"]}
        warnings.append(f"settlement times differ by {dt / 60:.0f} min")
    if a.index and b.index and a.index != b.index:
        warnings.append(f"different settlement index ({a.index} vs {b.index})")
    return {"match": "near" if warnings else "exact", "warnings": warnings}


def best_match(spec: EventSpec, candidates: list) -> tuple | None:
    """Pick the single closest comparable contract from ``[(spec, payload), ...]``.

    Only one contract per venue may be used, otherwise a ladder of nearby
    strikes would be counted as several independent opinions.
    Returns (payload, comparison) or None.
    """
    best, best_key = None, None
    for cand, payload in candidates:
        r = compare(spec, cand)
        if r["match"] == "none":
            continue
        key = (r["match"] != "exact",
               abs((cand.strike or 0) - (spec.strike or 0)),
               abs((cand.settle_ts or 0) - (spec.settle_ts or 0)))
        if best_key is None or key < best_key:
            best, best_key = (payload, r), key
    return best
