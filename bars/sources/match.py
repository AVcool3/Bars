"""Deciding when two contracts on different venues are "the same question".

This is the hard, unglamorous part of multi-source bars. Two contracts are
only comparable if they settle on the same thing: same asset, same direction
(above/below), same strike and the same moment. Every contract is first
turned into a canonical ``EventSpec``; matching then compares specs with
written tolerances, and every difference that remains becomes a warning
shown to the user instead of being hidden.

Match levels returned by ``compare`` (best first):
* ``exact``: every settlement fact listed in ``REQUIRED`` is known on both
  sides and equal.
* ``near``: all of them are known and agree within the tolerances below, but
  something differs a little (a cent on the strike, minutes on the time, a
  different price index); each difference is a warning.
* ``unconfirmed``: nothing known differs, but at least one required fact is
  missing on one or both sides, so we cannot show they are the same
  question. ``reasons`` lists what is missing. (Before, a missing field was
  silently skipped, so "unknown" counted as "equal" and such pairs came out
  ``exact``; found by an outside review.)
* ``none``: a known fact differs (asset, direction, strike, time, meeting).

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

# Settlement facts that must be known on BOTH sides before two contracts can
# be an "exact" (or "near") match, per kind of question. The strike
# direction (above vs below) is not listed because it is part of ``kind``:
# the from_* parsers return None for a contract whose direction they cannot
# read, so a spec always has one. Add a field here to make it mandatory.
REQUIRED = {
    "price_above": ("strike", "settle_ts", "index"),
    "fed_decision": ("strike", "settle_ts", "meeting"),
}
_FIELD_LABEL = {"strike": "strike", "settle_ts": "settlement time",
                "index": "settlement index", "meeting": "FOMC meeting"}
_LEVEL_RANK = {"exact": 0, "near": 1, "unconfirmed": 2}   # used by best_match: lower is better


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


def _field(spec: EventSpec, name: str):
    """A settlement fact of ``spec``; ``meeting`` lives in ``extra``."""
    return spec.extra.get(name) if name == "meeting" else getattr(spec, name)


def compare(a: EventSpec, b: EventSpec) -> dict:
    """Are a and b the same question?

    Returns ``{"match": exact|near|unconfirmed|none, "warnings": [...],
    "reasons": [...]}``. ``reasons`` lists the required settlement facts
    (see ``REQUIRED``) that are missing; they are copied into ``warnings``
    too, because callers show ``warnings`` to the user.
    """
    if a.kind != b.kind or a.asset != b.asset:
        return {"match": "none", "warnings": ["different question"], "reasons": []}
    # 1. Facts known on both sides that differ: refuse, or warn if within tolerance.
    warnings = []
    ma, mb = a.extra.get("meeting"), b.extra.get("meeting")
    if ma and mb and ma != mb:
        return {"match": "none", "warnings": ["different FOMC meeting"], "reasons": []}
    if a.strike is not None and b.strike is not None and a.strike != b.strike:
        rel = abs(a.strike - b.strike) / max(abs(a.strike), 1e-9)
        if a.kind == "fed_decision" or rel > STRIKE_TOL:
            return {"match": "none", "warnings": ["different strike"], "reasons": []}
        if rel > 1e-4:   # Kalshi writes $47,750 as 47749.99: treat a cent's difference as equal
            warnings.append(f"strikes differ by {rel:.2%}")
    if a.settle_ts is not None and b.settle_ts is not None and a.settle_ts != b.settle_ts:
        dt = abs(a.settle_ts - b.settle_ts)
        if dt > TIME_TOL_S:
            return {"match": "none", "warnings": ["different settlement time"], "reasons": []}
        warnings.append(f"settlement times differ by {dt / 60:.0f} min")
    if a.index and b.index and a.index != b.index:
        warnings.append(f"different settlement index ({a.index} vs {b.index})")
    # 2. Facts missing on either side: we cannot confirm equivalence, so the
    #    best this pair can be is "unconfirmed".
    reasons = []
    for name in REQUIRED.get(a.kind, ()):
        n_missing = sum(_field(s, name) in (None, "") for s in (a, b))
        if n_missing:
            where = "either contract" if n_missing == 2 else "one contract"
            reasons.append(f"no {_FIELD_LABEL[name]} on {where}: cannot confirm they settle the same way")
    level = "unconfirmed" if reasons else "near" if warnings else "exact"
    return {"match": level, "warnings": warnings + reasons, "reasons": reasons}


def best_match(spec: EventSpec, candidates: list) -> tuple | None:
    """Pick the single closest comparable contract from ``[(spec, payload), ...]``.

    Only one contract per venue may be used, otherwise a ladder of nearby
    strikes would be counted as several independent opinions.
    Returns (payload, comparison) or None. The comparison can be
    "unconfirmed" when no better candidate exists; its ``warnings`` then say
    which settlement facts are missing, and callers must show them.
    """
    best, best_key = None, None
    for cand, payload in candidates:
        r = compare(spec, cand)
        if r["match"] == "none":
            continue
        # Prefer the better level (exact, then near, then unconfirmed), then
        # the nearest strike, then the nearest settlement time.
        key = (_LEVEL_RANK[r["match"]],
               abs((cand.strike or 0) - (spec.strike or 0)),
               abs((cand.settle_ts or 0) - (spec.settle_ts or 0)))
        if best_key is None or key < best_key:
            best, best_key = (payload, r), key
    return best
