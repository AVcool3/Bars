"""Read a sentence that quotes a prediction market, with a language model.

WHY THIS EXISTS
---------------
The claim checker (``bars/verify.py``) has to know WHAT a sentence says before it
can say whether it is right: which number is the market's price, whether that
number is a limit ("more than 80%"), which Fed decision it is about, and which
month the event is in. Until now that was done with regular expressions. The
claim benchmark (reports/BENCHMARK.md) showed every one of the checker's
mistakes came from that step, for example:

    "Eighty-two percent of bettors ..."            spelled-out number, not read
    "rose 32% from 35% ... to 67%"                  checked 32%, the change
    "fell 10 pts in a day on Kalshi, from 34%"      the price (24%) is only implied
    "exactly two 2026 Fed hikes"                    read as "a hike of any size"
    "Back on November 1, ... the odds were 65%"     November read as the event month
    "the 'Above 4.1%' line ... trades with 51%"     4.1% read as the probability

This module asks Claude to turn the sentence into a small, fixed JSON object
(``ClaimReading`` below). ``verify.verify(..., reading=...)`` then uses those
fields instead of the regular expressions. Everything after the reading — the
price check, the freshness check, the Fed bucket arithmetic — is unchanged.

DESIGN RULES (change with care)
-------------------------------
1. The reader describes the SENTENCE, never the market. It is shown which
   market is being checked only so it can pick the right number when a sentence
   quotes several markets. It must not "fix" the sentence to fit the market:
   if a sentence says "58% chance the Fed cuts", the reading says "a cut of any
   size", even when the market is the 25 bp bucket. Catching that mismatch is
   the checker's job.
2. No key, no network: ``read_claim`` falls back to the old regex reader
   (``rules_reading``) and says so in ``source``. Pass ``strict=True`` (the
   benchmark does) to raise instead, so a run can't silently mix the two.
3. Every model reading is cached on disk, keyed by the prompt version, the
   model and the exact input. A frozen benchmark run therefore records exactly
   what the model said, and re-scoring it never calls the API again.
4. Bump ``PROMPT_VERSION`` whenever SYSTEM_PROMPT or SCHEMA changes, so old
   cache entries are not reused for a different question.

HOW TO USE
----------
    from bars.claim_reader import read_claim
    reading = read_claim("Eighty-two percent of bettors back a Democrat",
                         market_title="Will a Democrat win the NYC mayor race?")
    reading["probability"]      # 82.0  (percent, as the sentence states it)

Credentials: the Anthropic SDK reads ANTHROPIC_API_KEY (or a sign-in made with
``ant auth login``). Without either, you get the rules reading.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Settings you may want to change
# ---------------------------------------------------------------------------
MODEL = "claude-opus-5-5"          # the model that reads sentences
EFFORT = "medium"                  # thinking depth; extraction rarely needs more
MAX_TOKENS = 16000                 # room for thinking + the short JSON answer
PROMPT_VERSION = "reader-v1"       # bump when SYSTEM_PROMPT or SCHEMA changes
# Where model readings are cached. Override with BARS_READER_CACHE=/some/file.jsonl
DEFAULT_CACHE = Path(__file__).resolve().parents[1] / "benchmark2" / "reader_cache.jsonl"

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]

# ---------------------------------------------------------------------------
# What the model must return. Structured outputs guarantee the reply parses
# against this schema; ``_validate`` below still checks the values make sense.
# ---------------------------------------------------------------------------
_NULLABLE_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}
_NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        # The probability (0-100) the sentence gives for the checked market, at
        # the latest moment the sentence describes. null if it gives none.
        "probability": _NULLABLE_NUM,
        # True when that number is worked out rather than written
        # ("fell 10 points from 34%" -> 24, written nowhere).
        "probability_derived": {"type": "boolean"},
        # "exact" for "64%", "at_least" for "more than 80%", "at_most" for "under 20%".
        "bound": {"type": "string", "enum": ["exact", "at_least", "at_most"]},
        # True when the sentence gives the chance that the event does NOT happen
        # ("a 70% chance the Fed won't cut").
        "negated": {"type": "boolean"},
        # Only for a single Fed (FOMC) meeting decision; null otherwise, including
        # counts of moves over a year ("two hikes in 2026").
        "fed_decision": {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "properties": {
                        "direction": {"type": "string", "enum": ["cut", "hike", "hold"]},
                        "min_bp": {"type": "integer"},
                        "max_bp": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                    },
                    "required": ["direction", "min_bp", "max_bp"],
                    "additionalProperties": False,
                },
            ]
        },
        # Months the predicted EVENT is about ("the January meeting", "by December 31").
        # Not months that only say when a price was seen ("back on November 1").
        "event_months": {"type": "array", "items": {"type": "string", "enum": MONTHS}},
        # Numeric thresholds in the event itself (4.1 for "unemployment above 4.1%",
        # 100000 for "Bitcoin above $100k"). Not probabilities, not years.
        "thresholds": {"type": "array", "items": {"type": "number"}},
        # When the sentence says the price was seen, if that is earlier than the
        # writing ("back on November 1", "by June 16"). Free text, or null.
        "price_seen_at": _NULLABLE_STR,
        # One short line on anything ambiguous. Empty string if nothing.
        "notes": {"type": "string"},
    },
    "required": ["probability", "probability_derived", "bound", "negated", "fed_decision",
                 "event_months", "thresholds", "price_seen_at", "notes"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You read one sentence from a news article that quotes a prediction market \
(Kalshi, Polymarket or similar), and report what the sentence claims, as JSON.

You are told which market is being checked. Use that ONLY to pick which number in the \
sentence belongs to that market when the sentence quotes several markets. Never change \
what the sentence says to fit the market: if the sentence says "a 58% chance the Fed cuts", \
report a cut of any size even if the market is only the 25 bp bucket. Another program \
compares your reading with the market; your job is to be faithful to the words.

Fields:
- probability: the chance (0 to 100) the sentence gives for the checked market, at the \
LATEST moment it describes. Read numbers written in words ("Eighty-two percent" = 82). \
For "rose from 35% to 67%" give 67, not 35 and not the change of 32. For "fell 10 points \
from 34%" give 24 and set probability_derived to true. "65 cents" on a contract = 65. A \
number that is part of the event ("unemployment above 4.1%", "a lead of more than 9%") is \
NOT the probability. If several numbers could be the latest price, pick the one the \
sentence presents as where the market ended up, and say so in notes. null if the sentence \
gives no chance for this market.
- probability_derived: true only if you computed the number rather than copying it.
- bound: "at_least" for "more than / over / at least X%", "at_most" for "under / less than \
X%", otherwise "exact". Words like "about", "around", "nearly" are still "exact".
- negated: true if the number is the chance the event does NOT happen.
- fed_decision: only if the sentence is about the outcome of ONE Federal Reserve meeting. \
direction "cut", "hike" or "hold". min_bp/max_bp: the move sizes the sentence covers, in \
basis points. "the Fed cuts" = cut, 25, null (any size). "a quarter-point cut" or "a 25 bp \
cut" = cut, 25, 25. "a cut of 50 bp or more" = cut, 50, null. "holds rates" = hold, 0, 0. \
null for anything else, including the number of moves over a year ("two hikes in 2026").
- event_months: months that define the EVENT ("the January meeting" = january; "by December \
31" = december). Do not include months that only date when a price was seen, when the \
market opened, or when the article was written.
- thresholds: numbers that are part of the event's definition (4.1 for "above 4.1%", 100000 \
for "$100k", 9 for "a lead of more than 9 points"). Not probabilities, not years, not dates.
- price_seen_at: if the sentence says the price was seen at a time earlier than the writing \
("Back on November 1", "by June 16"), copy that phrase; otherwise null.
- notes: one short line on anything ambiguous; empty string if nothing."""

# A lock so two threads appending to the cache can't interleave lines.
_CACHE_LOCK = threading.Lock()


class ReaderError(RuntimeError):
    """The model could not produce a usable reading (refusal, cut off, bad values)."""


# ---------------------------------------------------------------------------
# The rules reader: the old regular expressions, returned in the same shape.
# Used when no API key is available, and as the baseline in the benchmark.
# ---------------------------------------------------------------------------
def rules_reading(sentence: str | None) -> dict:
    """Read the sentence with the regex rules from bars/verify.py, in the reader's shape."""
    from bars import verify as V          # imported here: verify does not import this module

    p = V.parse_probability(sentence)
    b = V.parse_bound(sentence)
    ft = V.fed_terms(sentence)
    fed = None
    if ft:
        d, lo, hi = ft
        fed = {"direction": {"C": "cut", "H": "hike", "0": "hold"}[d], "min_bp": int(lo),
               "max_bp": None if hi == math.inf else int(hi)}
    return {
        "probability": None if p is None else round(p * 100, 4),
        "probability_derived": False,
        "bound": {">=": "at_least", "<=": "at_most"}.get(b, "exact"),
        "negated": bool(V._NEG.search(sentence or "")),
        "fed_decision": fed,
        "event_months": sorted(V._months(sentence or "")),
        "thresholds": sorted(V._big_numbers(sentence or "")),
        "price_seen_at": None,
        "notes": "",
        "source": "rules",
    }


# ---------------------------------------------------------------------------
# Turning a reading into what verify.py works with
# ---------------------------------------------------------------------------
def to_verifier(reading: dict) -> dict:
    """The reading in verify.py's own terms.

    Returns {"stated": 0.64 | None, "bound": ">=" | "<=" | None,
             "fed": ("C"|"H"|"0", low_bp, high_bp) | None,
             "months": {"january", ...}, "thresholds": {4.1, ...}, "negated": bool}
    """
    p = reading.get("probability")
    fed = reading.get("fed_decision")
    ft = None
    if fed:
        d = {"cut": "C", "hike": "H", "hold": "0"}[fed["direction"]]
        if d == "0":
            ft = ("0", 0.0, 0.0)
        else:
            lo = float(fed.get("min_bp") or 25)
            hi = math.inf if fed.get("max_bp") is None else float(fed["max_bp"])
            ft = (d, lo, hi)
    return {
        "stated": None if p is None else round(float(p) / 100, 6),
        "bound": {"at_least": ">=", "at_most": "<="}.get(reading.get("bound")),
        "fed": ft,
        "months": {m.lower() for m in reading.get("event_months") or []},
        "thresholds": {float(x) for x in reading.get("thresholds") or []},
        "negated": bool(reading.get("negated")),
    }


# ---------------------------------------------------------------------------
# The model reader
# ---------------------------------------------------------------------------
def _user_message(sentence: str, market_title: str | None, outcome_label: str | None,
                  published: str | None) -> str:
    """The text Claude sees. Kept deterministic so the cache key is stable."""
    lines = [f"Sentence: {sentence.strip()}"]
    if market_title:
        lines.append(f"Market being checked: {market_title.strip()}")
    if outcome_label:
        lines.append(f"Outcome being checked: {outcome_label.strip()}")
    if published:
        lines.append(f"Article published: {published.strip()}")
    return "\n".join(lines)


def cache_key(sentence: str, market_title: str | None = None, outcome_label: str | None = None,
              published: str | None = None, model: str = MODEL) -> str:
    """A stable id for one reading request: prompt version + model + exact input."""
    blob = json.dumps({"v": PROMPT_VERSION, "model": model,
                       "msg": _user_message(sentence, market_title, outcome_label, published)},
                      sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def _cache_path(cache: str | Path | None) -> Path:
    return Path(cache or os.environ.get("BARS_READER_CACHE") or DEFAULT_CACHE)


def load_cache(cache: str | Path | None = None) -> dict[str, dict]:
    """All cached readings, by key. A missing file is an empty cache."""
    path = _cache_path(cache)
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["key"]] = rec
    return out


def _append_cache(rec: dict, cache: str | Path | None) -> None:
    path = _cache_path(cache)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _CACHE_LOCK, path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")


def _validate(r: dict) -> dict:
    """Reject readings whose values make no sense; tidy the rest."""
    p = r.get("probability")
    if p is not None and not (0 <= float(p) <= 100):
        raise ReaderError(f"probability out of range: {p}")
    fed = r.get("fed_decision")
    if fed:
        if fed["direction"] == "hold":
            fed["min_bp"], fed["max_bp"] = 0, 0
        elif fed["max_bp"] is not None and fed["max_bp"] < fed["min_bp"]:
            raise ReaderError(f"fed max_bp < min_bp: {fed}")
    r["event_months"] = sorted({m.lower() for m in r.get("event_months") or []})
    return r


def _call_model(client, message: str) -> tuple[dict, str]:
    """One API call. Returns (reading, model that answered)."""
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        # If Claude Opus 5.5 declines (a safety classifier false positive on an
        # ordinary news sentence), the API re-runs the request on a fallback
        # model inside the same call. We record which model answered.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT,
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": message}],
    )
    if resp.stop_reason == "refusal":
        cat = getattr(resp.stop_details, "category", None) if resp.stop_details else None
        raise ReaderError(f"model declined to read the sentence (category {cat})")
    if resp.stop_reason == "max_tokens":
        raise ReaderError("reply was cut off at max_tokens")
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if text is None:
        raise ReaderError("no text block in the reply")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ReaderError(f"reply was not JSON: {e}") from e
    return _validate(data), resp.model


# Other names people give the key, compared without regard to upper/lower case
# (so "Anthropic_API_KEY" works too). The exact name ANTHROPIC_API_KEY, which is
# what the SDK itself reads, always wins.
# BARS_LLM_KEY is the recommended name in a cloud session: a fresh session did not
# receive a variable saved as "Anthropic_API_KEY", most likely because the
# platform holds back names that would change which key Claude Code itself uses.
KEY_ALIASES = ("bars_llm_key", "anthropic_api_key", "anthro_key", "anthropic_key")


def _aliased_key() -> str | None:
    """The value of the first environment variable whose lower-cased name is in KEY_ALIASES."""
    by_lower = {name.lower(): value for name, value in os.environ.items() if value}
    for alias in KEY_ALIASES:
        if alias in by_lower:
            return by_lower[alias]
    return None


def make_client():
    """An Anthropic client. Uses ANTHROPIC_API_KEY / a saved sign-in as the SDK does,
    or a key stored under one of KEY_ALIASES (any letter case)."""
    import anthropic
    if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        key = _aliased_key()
        if key:
            return anthropic.Anthropic(api_key=key)
    return anthropic.Anthropic()


def read_claim(sentence: str, market_title: str | None = None, outcome_label: str | None = None,
               published: str | None = None, *, client=None, cache: str | Path | None = None,
               use_cache: bool = True, strict: bool = False) -> dict:
    """Read one sentence. Returns the reading dict (see SCHEMA) plus:

        source: "llm" (fresh model call), "cache" (an earlier model call) or "rules"
        model:  the model that answered (llm/cache only)
        key:    the cache key
        error:  why the rules reader was used instead (rules only)

    client: an ``anthropic.Anthropic()``-like object. Created on first use if None.
    strict: raise instead of falling back to the rules reader.
    """
    key = cache_key(sentence, market_title, outcome_label, published)
    if use_cache:
        hit = load_cache(cache).get(key)
        if hit:
            return dict(hit["reading"], source="cache", model=hit.get("model"), key=key)
    message = _user_message(sentence, market_title, outcome_label, published)
    try:
        if client is None:
            client = make_client()
        reading, model = _call_model(client, message)
    except Exception as e:  # no SDK, no key, network, refusal, bad reply
        if strict:
            raise
        return dict(rules_reading(sentence), key=key, error=f"{type(e).__name__}: {e}")
    if use_cache:
        _append_cache({"key": key, "prompt_version": PROMPT_VERSION, "requested_model": MODEL,
                       "model": model, "message": message, "reading": reading}, cache)
    return dict(reading, source="llm", model=model, key=key)


def reader_for(*, published: str | None = None, strict: bool = False, cache: str | Path | None = None,
               client=None):
    """A ``reader`` function for verify(): reads the sentence for the contract verify() fetched.

        verify(venue, market_id, fetch, claim=s, reader=reader_for())
    """
    def _read(sentence: str, contract: dict) -> dict:
        return read_claim(sentence, market_title=contract.get("title"), outcome_label=contract.get("label"),
                          published=published, client=client, cache=cache, strict=strict)
    return _read
