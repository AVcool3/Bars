"""Reviewed table of political/macro events listed on both Kalshi and Polymarket.

Why a hand-written table: two venues' "who wins 2028" contracts can settle on
different rules (e.g. Kalshi's "person" market vs a party market, or a
nominee market that resolves at the convention vs on a withdrawal). Each row
below was checked by reading both venues' rules; anything not in the table is
NOT matched. Adding a row is a deliberate, reviewable act (a one-line PR).

Within a mapped event, outcomes are matched by candidate name after
normalisation ("J.D. Vance" == "JD Vance"). Names that do not normalise to the
same string are left unmatched rather than guessed.
"""

from __future__ import annotations

import re
import unicodedata

# kalshi_event: event ticker prefix (series + "-" + period)
# polymarket_event: the Gamma event slug
EVENTS = [
    {"id": "us-pres-2028-winner", "category": "politics",
     "kalshi_event": "KXPRESPERSON-28", "polymarket_event": "presidential-election-winner-2028",
     "rules_note": "both: person who wins the 2028 US presidential election"},
    {"id": "us-pres-2028-dem-nominee", "category": "politics",
     "kalshi_event": "KXPRESNOMD-28", "polymarket_event": "democratic-presidential-nominee-2028",
     "rules_note": "both: Democratic party nominee for 2028"},
    {"id": "us-pres-2028-rep-nominee", "category": "politics",
     "kalshi_event": "KXPRESNOMR-28", "polymarket_event": "republican-presidential-nominee-2028",
     "rules_note": "both: Republican party nominee for 2028"},
    # Macro: one FOMC meeting each. Kalshi ">25bps" and Polymarket "50+ bps"
    # are the same outcome because the Fed moves in 25 bp steps.
    {"id": "fomc-2027-01", "category": "macro", "pair_by": "fed",
     "kalshi_event": "KXFEDDECISION-27JAN", "polymarket_event": "fed-decision-in-january-20260729233815502",
     "rules_note": "both: upper bound change at the January 2027 FOMC meeting"},
    {"id": "fomc-2027-03", "category": "macro", "pair_by": "fed",
     "kalshi_event": "KXFEDDECISION-27MAR", "polymarket_event": "fed-decision-in-march-2027",
     "rules_note": "both: upper bound change at the March 2027 FOMC meeting"},
]

_NICK = {"jd vance": "jd vance", "j d vance": "jd vance", "aoc": "alexandria ocasiocortez"}


def norm_name(s: str | None) -> str:
    """'J.D. Vance' -> 'jd vance'; 'Éric Zemmour' -> 'eric zemmour'."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z ]", "", s.lower().replace("-", ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\b([a-z]) ([a-z])\b(?= )", r"\1\2", s)        # "j d vance" -> "jd vance"
    return _NICK.get(s, s)


def fed_outcome(text: str | None) -> str:
    """Kalshi suffix or Polymarket label -> one code: C26 C25 H0 H25 H26.

    'C25' / '25 bps decrease' -> 'C25'; 'Cut >25bps' / '50+ bps decrease' -> 'C26';
    'No change' / 'Fed maintains rate' / 'H0' -> 'H0'. Unknown -> ''.
    '25+ bps increase' -> '' on purpose: it covers BOTH the 25 bp and the
    larger buckets, so it has no single counterpart and must not be paired
    (found in the Study 2 match review).
    """
    t = (text or "").strip().lower()
    if re.fullmatch(r"[ch]\d+", t):
        return t.upper()
    if re.search(r"\b25\s*\+", t):
        return ""
    if "no change" in t or "maintain" in t:
        return "H0"
    up = "increase" in t or "hike" in t
    down = "decrease" in t or "cut" in t
    if not (up or down):
        return ""
    big = "50+" in t or ">25" in t or "more than 25" in t
    return ("H" if up else "C") + ("26" if big else "25")


def outcome_key(ev: dict, market: dict, venue: str) -> str:
    """The name two venues' outcomes are matched on, for one mapped event."""
    if ev.get("pair_by") == "fed":
        return fed_outcome(market.get("ticker", "").rsplit("-", 1)[-1] if venue == "kalshi"
                           else market.get("groupItemTitle"))
    return norm_name(market.get("yes_sub_title") if venue == "kalshi" else market.get("groupItemTitle"))


def event_for_kalshi(ticker: str) -> dict | None:
    return next((e for e in EVENTS if ticker.startswith(e["kalshi_event"] + "-")), None)


def event_for_polymarket(slug: str | None) -> dict | None:
    return next((e for e in EVENTS if slug == e["polymarket_event"]), None)


def pair_outcomes(kalshi_markets: list[dict], poly_markets: list[dict],
                  ev: dict | None = None) -> list[tuple[dict, dict]]:
    """Pair Kalshi and Polymarket markets in one mapped event by outcome.

    Candidates are matched by normalised name (Kalshi ``yes_sub_title``,
    Polymarket ``groupItemTitle``); Fed meetings by outcome code. A key that
    appears twice on one side is ambiguous and skipped.
    """
    ev = ev or {}

    def index(ms, venue):
        out, dup = {}, set()
        for m in ms:
            n = outcome_key(ev, m, venue)
            if not n:
                continue
            if n in out:
                dup.add(n)
            out[n] = m
        return {k: v for k, v in out.items() if k not in dup}

    k, p = index(kalshi_markets, "kalshi"), index(poly_markets, "polymarket")
    return [(k[n], p[n]) for n in sorted(k.keys() & p.keys())]
