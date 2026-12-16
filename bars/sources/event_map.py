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


# --- Fed outcome labels -----------------------------------------------------
#
# Code scheme (the same one Kalshi uses in its KXFEDDECISION tickers, extended):
#   H0        hold / no change
#   C25, H50  cut / hike of EXACTLY that many basis points
#   C26, H26  cut / hike of MORE THAN 25 bp  (Kalshi ">25bps", Polymarket "50+")
#   C51, H51  cut / hike of MORE THAN 50 bp  (Polymarket "75+", ">50bps")
# i.e. an open-ended bucket "more than N" is coded N+1. Because the Fed moves
# in 25 bp steps, "N or more" is the same bucket as "more than N-25", so
# "50+" and ">25" both become 26. Two labels pair only on an identical code.
#
# Every word in a label must be in _FED_WORDS, otherwise the label means
# something we do not parse (dissent counts, several meetings like
# "Cut–Pause–Cut", percentages, ...) and we return "" rather than guess.
# To support a new phrasing, add its words here and a row to
# tests/test_fed_outcome.py.
_FED_UP = {"increase", "increases", "hike", "hikes", "raise", "raises"}
_FED_DOWN = {"decrease", "decreases", "cut", "cuts", "lower", "lowers"}
_FED_HOLD = {"maintain", "maintains", "hold", "holds", "unchanged", "change"}
_FED_STRICT = {">", "more", "over", "above"}       # "more than N": strictly above N
_FED_AT_LEAST = {"+", "≥", "least"}                 # "N+", "at least N": N or above
_FED_WORDS = (_FED_UP | _FED_DOWN | _FED_HOLD | _FED_STRICT | _FED_AT_LEAST
              | {"bps", "bp", "basis", "point", "points", "rate", "rates", "interest",
                 "fed", "federal", "reserve", "no", "by", "of", "the", "than", "at", "or"})


def fed_outcome(text: str | None) -> str:
    """Kalshi suffix or Polymarket label for ONE Fed meeting -> outcome code.

    See the code scheme above. Examples (all from real venue data):
    'C25' / 'Cut 25bps' / '25 bps decrease' -> 'C25';
    'C26' / 'Cut >25bps' / '50+ bps decrease' -> 'C26';
    '50 bps decrease' -> 'C50' (exactly 50: NOT the same as '50+');
    '75+ bps decrease' -> 'C51';
    'H0' / 'No change' / 'Fed maintains rate' / 'Hike 0bps' / 'No cut/hike' -> 'H0'.
    '' (never paired) for anything unknown or ambiguous, including:
    '25+ bps increase' -- it covers BOTH the 25 bp and the larger buckets, so
    it has no single counterpart (found in the Study 2 match review);
    'Cut' with no size; '25bp cut, Dissents: ≤2'; 'Cut–Pause–Cut'.

    History: the old version only looked for the literal strings '50+' /
    '>25' and coded every other cut as C25, so '50 bps decrease' and
    '75+ bps decrease' became C25 (outside review), and 'Hike 0bps' /
    'No cut/hike' became H25.
    """
    t = (text or "").strip().lower()
    # Kalshi ticker suffix: already a code ("c25" -> "C25").
    if re.fullmatch(r"[ch]\d+", t):
        return t.upper()
    t = t.replace(">=", "≥")
    # Split into numbers, words and the symbols that carry meaning. Any other
    # character (",", ":", "/", dashes) is a separator; a decimal number or
    # "%" is kept as one token so it fails the vocabulary check below.
    tokens = re.findall(r"\d+(?:\.\d+)?|[a-z]+|[+>≥%≤<]", t)
    words = [w for w in tokens if not w.isdigit()]
    if not tokens or any(w not in _FED_WORDS for w in words):
        return ""
    nums = [int(w) for w in tokens if w.isdigit()]
    n_up = sum(w in _FED_UP for w in words)
    n_down = sum(w in _FED_DOWN for w in words)

    # Hold: "No change", "Fed maintains rate", "No cut/hike", "Hike 0bps".
    # A label that says "no" cancels the direction words that follow it.
    if any(w in _FED_HOLD for w in words) or words[:1] == ["no"] or (nums == [0] and (n_up or n_down)):
        return "H0" if not any(nums) else ""

    # A move: exactly one direction word and exactly one size.
    if n_up + n_down != 1 or len(nums) != 1:
        return ""
    n = nums[0]
    if n <= 0 or n % 25:
        return ""                                   # the Fed moves in 25 bp steps
    strict = any(w in _FED_STRICT for w in words)
    at_least = any(w in _FED_AT_LEAST for w in words)
    if strict and at_least:
        return ""
    if strict:
        floor = n               # "more than n"
    elif at_least:
        floor = n - 25          # "n or more" == "more than n-25"
    else:
        floor = None            # exactly n
    if floor is not None and floor <= 0:
        return ""               # "25+" == any move that way: spans 2+ buckets
    return ("H" if n_up else "C") + str(n if floor is None else floor + 1)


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
