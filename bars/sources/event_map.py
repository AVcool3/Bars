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


def event_for_kalshi(ticker: str) -> dict | None:
    return next((e for e in EVENTS if ticker.startswith(e["kalshi_event"] + "-")), None)


def event_for_polymarket(slug: str | None) -> dict | None:
    return next((e for e in EVENTS if slug == e["polymarket_event"]), None)


def pair_outcomes(kalshi_markets: list[dict], poly_markets: list[dict]) -> list[tuple[dict, dict]]:
    """Pair Kalshi and Polymarket markets in one mapped event by candidate name.

    Kalshi's candidate is ``yes_sub_title``; Polymarket's is ``groupItemTitle``.
    A name that appears twice on one side is ambiguous and skipped.
    """
    def index(ms, key):
        out, dup = {}, set()
        for m in ms:
            n = norm_name(m.get(key))
            if not n:
                continue
            if n in out:
                dup.add(n)
            out[n] = m
        return {k: v for k, v in out.items() if k not in dup}

    k, p = index(kalshi_markets, "yes_sub_title"), index(poly_markets, "groupItemTitle")
    return [(k[n], p[n]) for n in sorted(k.keys() & p.keys())]
