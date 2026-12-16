"""Study 2, stage 1: find the same question on Kalshi and Polymarket, BLIND.

Plan: docs/PREREG_CROSSVENUE.md ("Four stages"). Stage 1 may use only
titles, rules text and dates. It must never see prices, volumes, results or
anything that hints at them. This module does three things:

1. ``strip_kalshi`` / ``strip_poly_event``: keep an ALLOWLIST of metadata
   fields and drop everything else (results, settlement values, prices,
   volumes, actual close/settlement times). An allowlist is safer than a
   blocklist: if a venue adds a new outcome field tomorrow, it is dropped by
   default. Actual close times are dropped too, because a market that closed
   early often did so because the answer became known.
2. ``kalshi_events``: group stripped Kalshi markets into events.
3. ``candidates``: propose possible pairs by date and by words/names in
   common. Proposals are NOT matches: every one is reviewed against the
   written rules (docs/xv_matching_rules.md) before it can enter the table.

Edit ``DATE_WINDOW_DAYS`` / ``MIN_SCORE`` to propose more or fewer candidates;
that only changes how much has to be reviewed, never what counts as a match.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

from .sources.event_map import fed_outcome, norm_name

# ---------------------------------------------------------------------------
# 1. Allowlists
# ---------------------------------------------------------------------------
KALSHI_KEEP = ("ticker", "event_ticker", "title", "subtitle", "yes_sub_title", "no_sub_title",
               "rules_primary", "rules_secondary", "open_time", "expected_expiration_time",
               "market_type", "strike_type", "custom_strike")
POLY_EVENT_KEEP = ("id", "slug", "title", "description", "startDate", "endDate", "resolutionSource")
POLY_MARKET_KEEP = ("conditionId", "question", "groupItemTitle", "slug", "outcomes", "clobTokenIds",
                    "startDate", "endDate", "description", "negRisk", "negRiskOther", "resolutionSource")
RULES_MAX = 1500   # characters of rules text kept for review (enough to see the settlement terms)


def _cut(s, n=RULES_MAX):
    return s[:n] if isinstance(s, str) else s


def strip_kalshi(m: dict, series: str) -> dict:
    out = {k: _cut(m.get(k)) for k in KALSHI_KEEP if k in m}
    out["series"] = series
    return out


def strip_poly_event(e: dict) -> dict:
    out = {k: _cut(e.get(k)) for k in POLY_EVENT_KEEP if k in e}
    out["tags"] = sorted({t.get("label") for t in (e.get("tags") or []) if t.get("label")})
    out["markets"] = [{k: _cut(m.get(k), 600) for k in POLY_MARKET_KEEP if k in m}
                      for m in (e.get("markets") or [])]
    return out


# ---------------------------------------------------------------------------
# 2. Kalshi markets -> events
# ---------------------------------------------------------------------------
def _ts(iso) -> float | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def kalshi_events(markets: list[dict]) -> list[dict]:
    """One record per event_ticker: title, date, outcome labels, rules sample."""
    by = defaultdict(list)
    for m in markets:
        by[m["event_ticker"]].append(m)
    out = []
    for et, ms in by.items():
        title = Counter(m.get("title") or "" for m in ms).most_common(1)[0][0]
        dates = [t for t in (_ts(m.get("expected_expiration_time")) for m in ms) if t]
        out.append({"event_ticker": et, "series": ms[0]["series"], "title": title,
                    "date": max(dates) if dates else None,
                    "outcomes": [m.get("yes_sub_title") or m.get("subtitle") or "" for m in ms],
                    "tickers": [m["ticker"] for m in ms],
                    "rules": ms[0].get("rules_primary") or ""})
    return out


# ---------------------------------------------------------------------------
# 3. Candidate pairs
# ---------------------------------------------------------------------------
DATE_WINDOW_DAYS = 7     # proposals only; the 48 h rule is applied in review
MIN_SCORE = 0.25
TOP_K = 3                # proposals kept per Kalshi event
_STOP = set("""will the a an of in on to be by for who which what when win wins winner winning
is are 20 2024 2025 2026 2027 2028 at as or and with than more less after before next us u s
election elected race market markets yes no""".split())


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in _STOP and len(w) > 1}


def is_fed(title: str) -> bool:
    t = (title or "").lower()
    return "fed" in t.split() or "fomc" in t or "federal reserve" in t or "interest rate" in t


def score(k: dict, p: dict) -> float:
    """Similarity in [0, 1]: title words in common, plus outcome names in common.

    Outcome names are often the strongest clue ("Mamdani", "Cuomo", "Sliwa"
    on both sides of a NYC mayor market) when the titles are phrased differently.
    """
    a, b = words(k["title"]), words(p["title"])
    title_j = len(a & b) / len(a | b) if a and b else 0.0
    ko = {norm_name(o) for o in k["outcomes"] if o}
    po = {norm_name(m.get("groupItemTitle") or "") for m in p["markets"]} - {""}
    names = len(ko & po) / min(len(ko), len(po)) if ko and po and min(len(ko), len(po)) >= 2 else 0.0
    fed = 0.5 if is_fed(k["title"]) and is_fed(p["title"]) else 0.0
    return max(title_j, names, fed + 0.5 * title_j)


def candidates(k_events: list[dict], p_events: list[dict]) -> list[dict]:
    """Up to TOP_K Polymarket proposals per Kalshi event, by date then score."""
    p_by_day = defaultdict(list)
    for p in p_events:
        t = _ts(p.get("endDate"))
        if t:
            p_by_day[int(t // 86400)].append(p)
    out = []
    for k in k_events:
        if not k["date"]:
            continue
        day = int(k["date"] // 86400)
        near = [p for d in range(day - DATE_WINDOW_DAYS, day + DATE_WINDOW_DAYS + 1) for p in p_by_day.get(d, [])]
        scored = sorted(((score(k, p), p) for p in near), key=lambda x: -x[0])
        for s, p in scored[:TOP_K]:
            if s >= MIN_SCORE:
                out.append({"kalshi_event": k["event_ticker"], "polymarket_event": p["slug"],
                            "polymarket_id": p["id"], "score": round(s, 3),
                            "days_apart": round(abs(k["date"] - _ts(p["endDate"])) / 86400, 2)})
    return out


def outcome_pairs(k_markets: list[dict], p_event: dict, pair_by: str) -> list[tuple[str, str]]:
    """(Kalshi ticker, Polymarket conditionId) for each matched outcome.

    pair_by: "name" (candidate names), "fed" (Fed outcome codes) or "binary"
    (one yes/no market on each side asking the same question). Only
    Polymarket markets whose outcomes are exactly ["Yes", "No"] are used, so
    the price we read later is always the price of "Yes". Keys that appear
    twice on one side are ambiguous and dropped.
    """
    pms = [m for m in p_event["markets"] if _yes_no(m.get("outcomes"))]
    if pair_by == "binary":
        return [(k_markets[0]["ticker"], pms[0]["conditionId"])] if len(k_markets) == 1 and len(pms) == 1 else []

    def key_k(m):
        return (fed_outcome(m["ticker"].rsplit("-", 1)[-1]) if pair_by == "fed"
                else norm_name(m.get("yes_sub_title") or m.get("subtitle")))

    def key_p(m):
        return fed_outcome(m.get("groupItemTitle")) if pair_by == "fed" else norm_name(m.get("groupItemTitle"))

    def index(ms, key, idf):
        seen, dup = {}, set()
        for m in ms:
            x = key(m)
            if not x:
                continue
            if x in seen:
                dup.add(x)
            seen[x] = idf(m)
        return {x: v for x, v in seen.items() if x not in dup}

    a = index(k_markets, key_k, lambda m: m["ticker"])
    b = index(pms, key_p, lambda m: m["conditionId"])
    return [(a[x], b[x]) for x in sorted(a.keys() & b.keys())]


def _yes_no(outcomes) -> bool:
    import json
    if isinstance(outcomes, str):
        try:
            outcomes = json.loads(outcomes)
        except ValueError:
            return False
    return list(outcomes or []) == ["Yes", "No"]


def utc_day(t: float) -> str:
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")
