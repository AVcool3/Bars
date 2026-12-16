"""Verify a sentence about a prediction market before it is published or acted on.

This is the engine behind ``POST /v1/verify`` (bars/api/app.py) and the MCP
tool ``verify_claim``. Example input:

    claim  = "Markets imply a 64% chance the Fed cuts rates in March"
    venue  = "kalshi", market_id = "KXFEDDECISION-27MAR-C25"

and it answers, with evidence, the questions an editor would ask:

    price          Does the stated 64% match the live market (bid / ask / last)?
    freshness      Is the market's price current (last trade, bid-ask spread)?
    stated_time    Was the number quoted long ago (prices move)?
    market_status  Is the market still open, or already closed / settled?
    contract_terms Does the sentence describe what the contract actually pays on?
                   ("the Fed cuts" vs a contract that pays only on EXACTLY a
                   25 bp cut; wrong month; a threshold the contract doesn't use)
    cross_venue    Does the same question trade elsewhere, and is it really the
                   same question?

Each check returns pass / warn / fail / unknown with a plain-English detail.
The verdict is "needs_correction" if any check fails, "cannot_verify" if there
is no live quote to compare against, else "ok". ``suggested_text`` is a
corrected sentence that names the venue, the exact contract and the time.

Design notes (so you can change it later):
* No network here. Everything external comes through ``VerifyFetchers``; the
  API passes real ones (bars/api/verify_fetchers.py), tests pass fakes.
* Claim parsing is deliberately simple and rule-based (regexes below), so
  every decision can be read and audited. An AI agent calling the API can
  also pass ``stated_probability`` directly instead of relying on parsing.
* Thresholds are module constants (PRICE_SLACK, FRESH_H, ...): change them
  in one place.
* The Fed logic understands bucket contracts ("Cut 25bps", "Cut >25bps",
  "50+ bps decrease", "No change"). When a sentence covers several buckets
  ("the Fed cuts" = 25 OR 50 OR more), it adds up the sibling buckets' prices
  to give the probability the sentence actually claims.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from typing import Callable

import pandas as pd

# ---------------------------------------------------------------------------
# Thresholds (all in probability units or hours)
# ---------------------------------------------------------------------------
PRICE_SLACK = 0.01      # a stated price within bid-1pt .. ask+1pt counts as matching
RANGE_SLACK = 0.02     # "as of" mode: within 2 pts of the price range around the stated time
PRICE_CLOSE = 0.03      # within 3 pts of the mid (but outside the book): warn, not fail
WIDE_SPREAD = 0.10      # bid-ask wider than 10 pts: the price is poorly defined
FRESH_H = 6             # last trade within 6 h: fresh
STALE_H = 48            # older than 48 h: stale (fail when quoting it as current)
QUOTE_AGE_H = 6         # a number quoted more than 6 h ago: warn
VENUE_GAP = 0.02        # two venues more than 2 pts apart: worth saying (fee band)

VENUE_NAMES = {"kalshi": "Kalshi", "polymarket": "Polymarket", "gemini": "Gemini"}


@dataclass
class VerifyFetchers:
    """What the verifier needs from the outside world. Swap for fakes in tests.

    contract(venue, id) -> dict, or None if the market doesn't exist:
        {title, label, rules, status ("open"|"closed"|"settled"), close_time (ISO),
         url, bid, ask, last (0-1 or None), last_trade_ts (unix seconds or None),
         event_id (or None)}
    siblings(venue, id, contract) -> list of contract dicts for the other
        outcomes of the same event (used to add up Fed buckets). Optional.
    cross_venue(venue, id, contract) -> list of
        {venue, id, title, price, equivalence ("exact"|"unconfirmed"|"different"), reasons}
    """
    contract: Callable
    siblings: Callable = lambda venue, id, c: []
    cross_venue: Callable = lambda venue, id, c: []


# ---------------------------------------------------------------------------
# 1. Reading the claim
# ---------------------------------------------------------------------------
_PROB = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(%|percent\b|per cent\b|prozent\b|¢|cents?\b)", re.I)
_FROM = re.compile(r"\bfrom\b(?:\s+\S+){0,6}\s*$", re.I)      # "... fallen from (a record) 70%"
_LOWER = re.compile(r"\b(more than|over|above|at least|greater than|higher than|upwards of|north of)\s*$", re.I)
_UPPER = re.compile(r"\b(less than|under|below|at most|lower than|south of)\s*$", re.I)


def _prob_match(text: str):
    """The match for the number the sentence presents as the market's CURRENT price:
    the first one, except in "from X to Y" wording, where it is Y."""
    ms = list(_PROB.finditer(text or ""))
    if not ms:
        return None
    if len(ms) > 1 and _FROM.search(text[:ms[0].start()]) and re.search(r"\bto\b", text[ms[0].end():ms[1].start()], re.I):
        return ms[1]
    return ms[0]


def parse_probability(text: str | None) -> float | None:
    """The sentence's probability ("64%", "64 percent", "64¢", "64 Prozent") as 0.64.
    For "from 70% to 18%" it is the current one (18%). None if absent."""
    m = _prob_match(text or "")
    if not m:
        return None
    v = float(m.group(1)) / 100
    return v if 0 <= v <= 1 else None


def parse_bound(text: str | None) -> str | None:
    """">=" for "more than 80%", "<=" for "below 20%", None for a plain number."""
    m = _prob_match(text or "")
    if not m:
        return None
    before = text[:m.start()]
    if _LOWER.search(before):
        return ">="
    if _UPPER.search(before):
        return "<="
    return None


# Fed decisions: a claim or a contract is turned into (direction, low, high)
# in basis points. Direction: "C" cut, "H" hike, "0" hold. [low, high] is the
# range of move sizes covered; math.inf = "or more".
_CUT = r"\b(cut|cuts|cutting|lower|lowers|lowering|reduce|reduces|decrease|decreases|ease|eases)\b"
_HIKE = r"\b(hike|hikes|hiking|raise|raises|raising|increase|increases|tighten|tightens)\b"
_HOLD = r"\b(hold|holds|pause|pauses|unchanged|no change|keep rates|keeps rates|leave rates|maintain|maintains)\b"
_SIZE_WORDS = {"quarter[- ]point": 25, "half[- ]point": 50, "three[- ]quarter[- ]point": 75}


def fed_terms(text: str | None) -> tuple[str, float, float] | None:
    """(direction, low_bp, high_bp) for a Fed sentence or contract label, else None.

    Examples:
        "the Fed cuts rates"            -> ("C", 25, inf)   any cut
        "a 25 bp cut" / "Cut 25bps"     -> ("C", 25, 25)    exactly 25
        "Cut >25bps" / "50+ bps decrease" -> ("C", 50, inf)
        "at least 25 bp"                -> (dir, 25, inf)
        "No change" / "holds rates"     -> ("0", 0, 0)
    """
    t = (text or "").lower()
    # Only Fed-like text: a Fed word, "rate(s)", a size in bps ("25bps" has no
    # word break before "bps", hence \d\s*bps), or a bare bucket label like "No change".
    if not re.search(r"\b(fed|fomc|federal reserve|rates?|basis points?|no change)\b|\d\s*\+?\s*bps?\b", t):
        return None
    cut, hike, hold = re.search(_CUT, t), re.search(_HIKE, t), re.search(_HOLD, t)
    # "Hike 0bps" / "Cut 0bps" are how some venues spell "no change".
    if re.search(r"\b0\s*bps?\b", t) or (hold and not (cut or hike)):
        return ("0", 0.0, 0.0)
    if bool(cut) == bool(hike):          # neither, or both (ambiguous): don't guess
        return None
    d = "C" if cut else "H"
    size = None
    m = re.search(r"(>|more than|over|above|higher than|greater than|bigger than|larger than)?\s*(\d{2,3})\s*(\+)?\s*(bps?|basis points?)", t)
    if m:
        size = float(m.group(2))
        if m.group(1):                   # ">25bps" = more than 25 = 50 or more
            return (d, size + 25, math.inf)
        if m.group(3) or re.search(r"\b(at least|or more)\b", t):
            return (d, size, math.inf)
        return (d, size, size)
    for pat, bp in _SIZE_WORDS.items():
        if re.search(pat, t):
            open_ = bool(re.search(r"\b(at least|or more)\b", t))
            return (d, float(bp), math.inf if open_ else float(bp))
    return (d, 25.0, math.inf)           # direction only: any size


def describe_fed(terms: tuple[str, float, float]) -> str:
    d, lo, hi = terms
    if d == "0":
        return "no change in rates"
    word = "cut" if d == "C" else "hike"
    if hi == math.inf:
        return f"a {word} of any size" if lo <= 25 else f"a {word} of {lo:.0f} bp or more"
    return f"a {word} of exactly {lo:.0f} bp"


def _covers(outer: tuple, inner: tuple) -> bool:
    """True if every outcome of ``inner`` is also an outcome of ``outer``."""
    return outer[0] == inner[0] and outer[1] <= inner[1] and inner[2] <= outer[2]


_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december"]
_NEG = re.compile(r"\b(not|won't|will not|doesn't|does not|fail to|fails to|no chance)\b", re.I)


def _months(text: str) -> set[str]:
    t = (text or "").lower()
    return {m for m in _MONTHS if re.search(rf"\b{m}\b", t)}


def _big_numbers(text: str) -> set[float]:
    """Numbers that look like thresholds ($95,000, 4.25, 100k), not years or percentages."""
    out = set()
    for m in re.finditer(r"\$?\s*(\d[\d,]*(?:\.\d+)?)\s*(k\b)?(%|¢|\s*percent)?", text or "", re.I):
        if m.group(3):
            continue                     # a probability, handled elsewhere
        raw = m.group(1).replace(",", "")
        try:
            v = float(raw) * (1000 if m.group(2) else 1)
        except ValueError:
            continue
        if 1900 <= v <= 2100 and "." not in raw:
            continue                     # a year
        if v >= 100 or ("." in raw and v < 20):   # prices like 95000, rates like 4.25
            out.add(v)
    return out


# ---------------------------------------------------------------------------
# 2. The checks
# ---------------------------------------------------------------------------
def _sentence(parts: list[str]) -> str:
    """Join findings into one sentence; capitalise only the first letter (keeps "March", "NO")."""
    s = "; ".join(parts)
    return s[:1].upper() + s[1:] + ("" if s.endswith(".") else ".")


def _check(cid, label, status, detail):
    return {"id": cid, "label": label, "status": status, "detail": detail}


def _pct(p):
    return "–" if p is None else f"{p * 100:.0f}%"


def _cents(p):
    return "–" if p is None else f"{p * 100:.0f}¢"


def _num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def quote_of(c: dict, now: float) -> dict:
    """Bid / ask / last / mid and how old the last trade is."""
    bid, ask, last = _num(c.get("bid")), _num(c.get("ask")), _num(c.get("last"))
    # A 0¢ bid is a real quote ("nobody wants YES"), so bid may be 0; ask must be > 0.
    two_sided = bid is not None and ask is not None and 0 <= bid <= ask <= 1 and ask > 0
    mid = (bid + ask) / 2 if two_sided else last
    ts = _num(c.get("last_trade_ts"))
    age = (now - ts) / 3600 if ts else None
    return {"last": last, "bid": bid if two_sided else None, "ask": ask if two_sided else None,
            "mid": None if mid is None else round(mid, 4),
            "last_trade_age_hours": None if age is None else round(age, 2),
            "as_of": pd.Timestamp(now, unit="s", tz="UTC").isoformat()}


def check_price(stated, q, bound: str | None = None, recent: tuple | None = None) -> dict:
    """Is the stated number at the market?

    bound: ">=" ("more than 80%") or "<=" ("below 20%") makes the number a limit.
    recent: (low, high, description) — the price range around the stated time,
    given in "as of" mode (a sentence about a past moment is right if the number
    was the price around then, within RANGE_SLACK). Live checks pass None.
    """
    label = "Stated probability vs live market"
    book = f"bid {_cents(q['bid'])} / ask {_cents(q['ask'])}, last {_cents(q['last'])}"
    if stated is None:
        return _check("price", label, "unknown", f"No probability found in the sentence. Market: {book}.")
    if q["mid"] is None:
        return _check("price", label, "unknown", f"Stated {_pct(stated)}; the market has no quote or trade to compare.")
    lo = q["bid"] - PRICE_SLACK if q["bid"] is not None else q["mid"] - PRICE_SLACK
    hi = q["ask"] + PRICE_SLACK if q["ask"] is not None else q["mid"] + PRICE_SLACK
    if recent and recent[0] is not None:
        lo, hi = min(lo, recent[0] - RANGE_SLACK), max(hi, recent[1] + RANGE_SLACK)
    where = book + (f"; {recent[2]} {_cents(recent[0])}–{_cents(recent[1])}" if recent and recent[0] is not None else "")
    if bound == ">=" and hi >= stated:
        return _check("price", label, "pass", f"Stated more than {_pct(stated)}; {where}.")
    if bound == "<=" and lo <= stated:
        return _check("price", label, "pass", f"Stated less than {_pct(stated)}; {where}.")
    if recent and recent[0] is not None and round(lo, 6) <= stated <= round(hi, 6):
        return _check("price", label, "pass", f"Stated {_pct(stated)}; {where}.")
    if q["bid"] is not None:
        if q["bid"] - PRICE_SLACK <= stated <= q["ask"] + PRICE_SLACK:
            return _check("price", label, "pass", f"Stated {_pct(stated)}; {book}.")
    elif round(abs(stated - q["mid"]), 6) <= PRICE_SLACK:
        return _check("price", label, "pass", f"Stated {_pct(stated)}; last trade {_cents(q['last'])} (no two-sided book).")
    if round(abs(stated - q["mid"]), 6) <= PRICE_CLOSE:      # round: 0.61 - 0.58 is 0.0300000001 in floats
        return _check("price", label, "warn", f"Stated {_pct(stated)} is close to, but outside, the market: {book}.")
    return _check("price", label, "fail", f"Stated {_pct(stated)}; the market is at {_pct(q['mid'])} ({book}).")


def check_freshness(q) -> dict:
    label = "Is the market price current?"
    age, problems = q["last_trade_age_hours"], []
    if q["bid"] is not None and q["ask"] - q["bid"] > WIDE_SPREAD:
        problems.append(f"bid-ask spread is wide ({_cents(q['bid'])}–{_cents(q['ask'])}), so the price is poorly defined")
    if age is None:
        status = "warn" if problems else "unknown"
        return _check("freshness", label, status, "; ".join(problems) or "Time of the last trade unknown.")
    when = f"last trade {age:.1f} h ago" if age < 48 else f"last trade {age / 24:.0f} days ago"
    if age > STALE_H:
        # A caveat, not a failure: a sentence can quote an old price accurately,
        # and the price check already tests the number itself.
        return _check("freshness", label, "warn", f"{when}: the market is barely trading, so treat its price "
                      "as a weak signal" + ("; " + "; ".join(problems) if problems else ""))
    if age > FRESH_H or problems:
        return _check("freshness", label, "warn", "; ".join([when] + problems))
    return _check("freshness", label, "pass", when)


def check_stated_time(stated_as_of, now) -> dict:
    label = "When was the number quoted?"
    if not stated_as_of:
        return _check("stated_time", label, "unknown", "No time given; say when the price was observed.")
    try:
        t = pd.Timestamp(stated_as_of)
        t = t.tz_localize("UTC") if t.tzinfo is None else t
        age = (now - t.timestamp()) / 3600
    except (ValueError, TypeError):
        return _check("stated_time", label, "unknown", f"Could not read the time {stated_as_of!r}.")
    if age > QUOTE_AGE_H:
        return _check("stated_time", label, "warn", f"Quoted {age:.0f} h ago; compare with the live price above.")
    return _check("stated_time", label, "pass", f"Quoted {max(age, 0):.1f} h ago.")


def check_status(c) -> dict:
    label = "Is the market still trading?"
    s = c.get("status")
    if s == "open":
        return _check("market_status", label, "pass", f"Open; closes {c.get('close_time') or 'at an unknown time'}.")
    if s in ("closed", "settled"):
        return _check("market_status", label, "fail",
                      f"Market is {s}; its last price is no longer a live probability.")
    return _check("market_status", label, "unknown", "Status unknown.")


def check_terms(claim, c, siblings, reading: dict | None = None) -> tuple[dict, float | None, str | None]:
    """Does the sentence describe what the contract pays on?

    Returns (check, claim_probability, claim_description). claim_probability is
    the market-implied probability of what the SENTENCE says, when that differs
    from this one contract and can be computed by adding sibling buckets.

    reading: the sentence as read by bars/claim_reader.py (to_verifier() form).
    When given, its Fed decision, event months, thresholds and "not" flag are
    used instead of the regular expressions below. The CONTRACT side is still
    read with the regular expressions: contract labels are short and regular.
    """
    label = "Does the sentence match the contract's terms?"
    text = " ".join(str(x) for x in (c.get("title"), c.get("label")) if x)
    rules = (c.get("rules") or "").strip()
    rules_short = (rules[:220] + "…") if len(rules) > 220 else rules
    if not claim:
        return _check("contract_terms", label, "unknown", f"No sentence given. Contract pays YES if: {rules_short or text}"), None, None
    issues, notes = [], []
    implied = desc = None

    # (a) Fed bucket contracts
    ct = fed_terms(c.get("label")) or fed_terms(text)
    cl = reading["fed"] if reading is not None else fed_terms(claim)
    if ct and cl:
        if cl[0] != ct[0]:
            issues.append(f"the sentence is about {describe_fed(cl)}, but this contract pays on {describe_fed(ct)}")
        elif cl != ct:
            if _covers(cl, ct):
                # The sentence covers more outcomes than this contract: add up the buckets it covers.
                total, used = 0.0, []
                for s in [c] + list(siblings or []):
                    st = fed_terms(s.get("label")) or fed_terms(s.get("title"))
                    q = quote_of(s, time.time())
                    if st and _covers(cl, st) and q["mid"] is not None and st not in [u[0] for u in used]:
                        total += q["mid"]
                        used.append((st, q["mid"]))
                covered_all = siblings and any(u[0][2] == math.inf for u in used)
                if len(used) > 1 and (covered_all or cl[2] != math.inf):
                    implied = round(total, 4)
                    parts = ", ".join(f"{describe_fed(u[0])} {_pct(u[1])}" for u in used)
                    issues.append(f"the sentence covers {describe_fed(cl)}, but this contract pays only on "
                                  f"{describe_fed(ct)}. Adding the buckets ({parts}) gives about {_pct(implied)} "
                                  f"for what the sentence says")
                else:
                    issues.append(f"the sentence covers {describe_fed(cl)}, but this contract pays only on "
                                  f"{describe_fed(ct)}")
                desc = describe_fed(cl)
            else:
                issues.append(f"the sentence describes {describe_fed(cl)}, narrower or different than "
                              f"this contract ({describe_fed(ct)})")
    elif ct and not cl and re.search(r"\b(fed|fomc|federal reserve)\b", claim, re.I):
        notes.append(f"could not tell which decision the sentence means; this contract pays on {describe_fed(ct)}")

    # (b) month named in the sentence vs the contract's month
    cm = reading["months"] if reading is not None else _months(claim)
    # Only a month the contract itself names (e.g. a Fed meeting). The close date's month
    # is not what a contract is "for": "reached 70% in April" names when the price was seen.
    km = _months(text)
    if cm and km and not (cm & km):
        issues.append(f"the sentence says {', '.join(m.title() for m in sorted(cm))}, but the contract is for "
                      f"{', '.join(m.title() for m in sorted(km))}")

    # (c) a threshold in the sentence the contract doesn't use
    nums_claim = reading["thresholds"] if reading is not None else \
        _big_numbers(claim) - {float(y) for y in re.findall(r"\b(19\d\d|20\d\d)\b", claim)}
    nums_contract = _big_numbers(text + " " + rules)
    if nums_claim and nums_contract and not (nums_claim & nums_contract):
        notes.append(f"the sentence mentions {', '.join(f'{n:g}' for n in sorted(nums_claim))}; "
                     f"the contract uses {', '.join(f'{n:g}' for n in sorted(nums_contract)[:3])}")

    # (d) "won't happen" sentences quoting the YES price
    negated = reading["negated"] if reading is not None else bool(_NEG.search(claim))
    if negated and not _NEG.search(text):
        notes.append("the sentence is phrased as a 'no'; check it quotes the NO side (1 − YES price)")

    if issues:
        return _check("contract_terms", label, "fail", _sentence(issues + notes)), implied, desc
    if notes:
        return _check("contract_terms", label, "warn", _sentence(notes)), None, None
    if ct and cl:
        return _check("contract_terms", label, "pass", f"Matches: the contract pays on {describe_fed(ct)}."), None, None
    return _check("contract_terms", label, "unknown",
                  f"Not checked automatically. Contract pays YES if: {rules_short or text}"), None, None


def check_cross(this_mid, others) -> dict:
    label = "Same question on other venues"
    if not others:
        return _check("cross_venue", label, "unknown", "No matching market found on another venue.")
    parts, status = [], "pass"
    for o in others:
        name = VENUE_NAMES.get(o.get("venue"), o.get("venue"))
        p = _num(o.get("price"))
        eq = o.get("equivalence", "unconfirmed")
        if eq == "exact" and p is not None and this_mid is not None and abs(p - this_mid) > VENUE_GAP:
            status = "warn"
            parts.append(f"{name} {_pct(p)} ({abs(p - this_mid) * 100:.0f} pts apart)")
        elif eq != "exact":
            status = "warn" if status == "pass" else status
            why = "; ".join(o.get("reasons") or []) or "settlement terms not confirmed"
            parts.append(f"{name} {_pct(p)}, not confirmed to be the same question ({why})")
        else:
            parts.append(f"{name} {_pct(p)}, same question")
    return _check("cross_venue", label, status, "; ".join(parts) + ".")


# ---------------------------------------------------------------------------
# 3. Putting it together
# ---------------------------------------------------------------------------
def _when(now: float) -> str:
    t = pd.Timestamp(now, unit="s", tz="UTC")
    return f"{t:%H:%M} UTC, {t.day} {t:%b %Y}"


def suggested_text(venue, c, q, now, claim_prob=None, claim_desc=None, others=()) -> str | None:
    """A corrected sentence: names the venue, the exact contract, the price and the time."""
    if q["mid"] is None:
        return None
    name = VENUE_NAMES.get(venue, venue)
    what = c.get("title") or "this outcome"
    # Add the outcome label only when the title doesn't already spell it out (question titles do).
    if c.get("label") and c["label"].lower() not in what.lower() and not what.rstrip().endswith("?"):
        what = f"{what} ({c['label']})"
    book = f"bid {_cents(q['bid'])} / ask {_cents(q['ask'])}" if q["bid"] is not None else f"last trade {_cents(q['last'])}"
    s = f"On {name}, traders price \"{what}\" at about {_pct(q['mid'])} ({book}, {_when(now)})."
    if claim_prob is not None and claim_desc:
        s += f" Adding {name}'s buckets gives about {_pct(claim_prob)} for {claim_desc}."
    same = [o for o in others if o.get("equivalence") == "exact" and _num(o.get("price")) is not None]
    if same:
        s += " " + "; ".join(f"{VENUE_NAMES.get(o['venue'], o['venue'])} has the same question at {_pct(_num(o['price']))}"
                             for o in same) + "."
    return s


def verify(venue: str, market_id: str, fetch: VerifyFetchers, claim: str | None = None,
           stated_probability: float | None = None, stated_as_of: str | None = None,
           now: float | None = None, reading: dict | None = None, reader=None) -> dict:
    """Run every check and return the verification object (see module docstring).

    reading: optional output of bars.claim_reader.read_claim() for ``claim``. When
    given, the sentence's number, limit, Fed decision, months and thresholds come
    from it instead of the regular expressions. stated_probability still wins.
    reader: optional function (claim, contract) -> reading, called once the
    contract is fetched, so the reader can be told which market is being checked
    (see claim_reader.reader_for). Ignored when ``reading`` is given.
    """
    now = time.time() if now is None else now
    c = fetch.contract(venue, market_id)
    if not c:
        return {"verdict": "cannot_verify", "headline": f"No {VENUE_NAMES.get(venue, venue)} market with id {market_id!r}.",
                "checks": [], "market": None, "quote": None, "cross_venue": [], "suggested_text": None,
                "as_of": pd.Timestamp(now, unit="s", tz="UTC").isoformat()}
    if reading is None and reader is not None and claim:
        reading = reader(claim, c)
    rd = None
    if reading is not None:
        from bars.claim_reader import to_verifier   # local import: claim_reader imports this module
        rd = to_verifier(reading)
    if stated_probability is not None:
        stated = stated_probability
    elif rd is not None:
        stated = rd["stated"]
    else:
        stated = parse_probability(claim)
    q = quote_of(c, now)
    siblings = fetch.siblings(venue, market_id, c) or []
    others = fetch.cross_venue(venue, market_id, c) or []
    terms, claim_prob, claim_desc = check_terms(claim, c, siblings, rd)
    recent = (c.get("recent_low"), c.get("recent_high"), c.get("recent_label") or "recent range") \
        if c.get("recent_low") is not None else None
    if stated_probability is not None:
        bound = None
    elif rd is not None:
        bound = rd["bound"]
    else:
        bound = parse_bound(claim)
    price = check_price(stated, q, bound=bound, recent=recent)
    # A sentence that covers several buckets ("the Fed cuts" = 25 bp OR 50 bp+) is
    # RIGHT if its number matches the buckets added up, and wrong if it quotes one
    # bucket as if it were the whole event. So when the sum is known, the number
    # is judged against the sum, not against this one contract.
    if claim_prob is not None and stated is not None:
        if round(abs(stated - claim_prob), 6) <= PRICE_CLOSE:
            terms = _check("contract_terms", terms["label"], "pass",
                           f"The sentence covers {claim_desc}; this contract is one bucket of that, and the "
                           f"buckets add up to about {_pct(claim_prob)}, which matches the stated {_pct(stated)}.")
            price = _check("price", price["label"], "pass",
                           f"Stated {_pct(stated)}; the buckets for {claim_desc} add up to about {_pct(claim_prob)} "
                           f"(this bucket: {_pct(q['mid'])}).")
        else:
            price = _check("price", price["label"], "fail",
                           f"Stated {_pct(stated)}; {claim_desc} adds up to about {_pct(claim_prob)} across buckets "
                           f"(this bucket alone: {_pct(q['mid'])}).")
    checks = [price, check_freshness(q), check_stated_time(stated_as_of, now),
              check_status(c), terms, check_cross(q["mid"], others)]
    statuses = [k["status"] for k in checks]
    if q["mid"] is None:
        verdict = "cannot_verify"
        headline = "The market has no quote or trade to check the number against."
    elif "fail" in statuses:
        verdict = "needs_correction"
        failed = [k["label"].rstrip("?").lower() for k in checks if k["status"] == "fail"]
        headline = "Needs correction: " + "; ".join(failed) + "."
    else:
        verdict = "ok"
        warned = [k["label"].rstrip("?").lower() for k in checks if k["status"] == "warn"]
        headline = "Checks out" + (f", with caveats: {'; '.join(warned)}." if warned else ".")
    return {
        "verdict": verdict,
        "headline": headline,
        "checks": checks,
        "market": {"venue": venue, "id": market_id, "title": c.get("title"), "label": c.get("label"),
                   "rules": c.get("rules"), "status": c.get("status"), "close_time": c.get("close_time"),
                   "url": c.get("url")},
        "quote": q,
        "cross_venue": [{k: o.get(k) for k in ("venue", "id", "title", "price", "equivalence", "reasons")}
                        for o in others],
        "suggested_text": suggested_text(venue, c, q, now, claim_prob, claim_desc, others),
        "stated_probability": stated,
        "reading": reading,
        "as_of": q["as_of"],
    }
