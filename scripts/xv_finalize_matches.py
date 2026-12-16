"""Study 2, stage 1 (end) and stage 2: turn review decisions into the match table + census.

Inputs (git-ignored, data/xv/review/):
  all.json                 every reviewable candidate, keyed by id
  pass1_batch*.csv         first reviewer pass: id,decision,pair_by,reason
  pass2.csv                second, independent pass (optional until it exists)

Steps (docs/xv_matching_rules.md):
  1. A candidate is a match if pass 1 said match AND pass 2 (when it reviewed
     that candidate) did not disagree. Any disagreement -> exclude.
  2. One Polymarket event per Kalshi event: keep the one with more outcome
     pairs; a tie excludes both.
  3. Outcome pairs come from code (bars/xv_match.outcome_pairs), never by hand.
  4. Each market may appear in one pair only: the higher-scoring candidate wins.

Outputs:
  bars/sources/resolved_matches.csv        event-level table (committed; metadata only)
  bars/sources/resolved_outcome_pairs.csv  outcome-level pairs (committed; tickers/ids only)
  reports/xv_census.json + census text     counts only: no prices, no outcomes

Usage:  .venv/bin/python scripts/xv_finalize_matches.py [--pass2-sample]
  --pass2-sample  writes data/xv/review/pass2_input.jsonl (what pass 2 must review)
"""
from __future__ import annotations

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bars import xv_match as XM  # noqa: E402

R = ROOT / "data/xv/review"
PASS2_SEED, PASS2_SHARE, PASS2_SCORE = 2026, 0.20, 0.5


def read_pass(paths) -> dict:
    out = {}
    for p in paths:
        with open(p) as f:
            for row in csv.DictReader(f):
                out[row["id"].strip()] = {k: (v or "").strip() for k, v in row.items()}
    return out


def kalshi_markets() -> dict:
    by = defaultdict(list)
    for f in (ROOT / "data/xv/kalshi_meta").glob("*.json"):
        for m in json.loads(f.read_text()):
            by[m["event_ticker"]].append(m)
    return by


def pass2_sample(allc: dict, p1: dict) -> list[str]:
    """Pass 2 reviews: excluded candidates scoring >= 0.5 in events pass 1 left
    unmatched, plus a seeded random 20% of pass 1's matches."""
    matched_events = {allc[i]["kalshi_event"] for i, r in p1.items() if r["decision"] == "match"}
    excl = [i for i, r in p1.items() if r["decision"] != "match"
            and allc[i]["kalshi_event"] not in matched_events and allc[i]["score"] >= PASS2_SCORE]
    matches = sorted(i for i, r in p1.items() if r["decision"] == "match")
    rnd = random.Random(PASS2_SEED)
    sample = sorted(rnd.sample(matches, round(PASS2_SHARE * len(matches)))) if matches else []
    return sorted(set(excl) | set(sample))


def main() -> None:
    allc = json.loads((R / "all.json").read_text())
    p1 = read_pass(sorted(R.glob("pass1_batch*.csv")))
    missing = set(allc) - set(p1)
    if missing:
        sys.exit(f"pass 1 is missing {len(missing)} candidates, e.g. {sorted(missing)[:5]}")

    if "--pass2-sample" in sys.argv:
        ids = pass2_sample(allc, p1)
        with open(R / "pass2_input.jsonl", "w") as f:
            for i in ids:
                c = allc[i]
                f.write(json.dumps({"id": i, "kalshi_event": c["kalshi_event"], "polymarket_event": c["polymarket_event"],
                                    "days_apart": c["days_apart"], "auto_pair_options": c["auto_pair_options"],
                                    "kalshi": c["kalshi"], "polymarket": c["polymarket"]}) + "\n")
        print(f"pass 2 sample: {len(ids)} candidates -> {R / 'pass2_input.jsonl'}")
        return

    p2 = read_pass([R / "pass2.csv"]) if (R / "pass2.csv").exists() else {}
    log = Counter()

    # 1. Two-pass agreement.
    ok = {}
    for i, r in p1.items():
        if r["decision"] != "match":
            continue
        if i in p2 and (p2[i]["decision"] != "match" or p2[i].get("pair_by") != r["pair_by"]):
            log["dropped: pass 2 disagreed"] += 1
            continue
        if r["pair_by"] not in allc[i]["auto_pair_options"]:
            log["dropped: pair_by not available"] += 1
            continue
        ok[i] = r["pair_by"]
    # Pass 2 can also flag a pass-1 exclusion as a match; by the rule, any
    # disagreement means exclude, so those stay excluded (counted for the record).
    log["pass 2 said match where pass 1 excluded (kept excluded)"] = sum(
        1 for i, r in p2.items() if r["decision"] == "match" and p1[i]["decision"] != "match")

    # 2. One Polymarket event per Kalshi event.
    km = kalshi_markets()
    pev = {p["slug"]: p for p in json.loads((ROOT / "data/xv/poly_events.json").read_text())}
    per_event = defaultdict(list)
    for i, by in ok.items():
        c = allc[i]
        prs = XM.outcome_pairs(km[c["kalshi_event"]], pev[c["polymarket_event"]], by)
        per_event[c["kalshi_event"]].append((len(prs), c["score"], i, by, prs))
    chosen = []
    for ev, opts in per_event.items():
        opts.sort(key=lambda x: (-x[0], -x[1]))
        if len(opts) > 1 and opts[0][0] == opts[1][0]:
            log["kalshi events dropped: tie between Polymarket events"] += 1
            continue
        chosen.append(opts[0])

    # 4. Each market in one pair only (higher score wins).
    chosen.sort(key=lambda x: -x[1])
    used_k, used_p, events, pairs = set(), set(), [], []
    for n, s, i, by, prs in chosen:
        c = allc[i]
        kept = [(k, p) for k, p in prs if k not in used_k and p not in used_p]
        log["outcome pairs dropped: market already used"] += len(prs) - len(kept)
        if not kept:
            continue
        used_k |= {k for k, _ in kept}
        used_p |= {p for _, p in kept}
        anchor_day = min(c["kalshi"]["date"], c["polymarket"]["date"])   # approximate; stage 3 uses scheduled closes
        events.append({"kalshi_event": c["kalshi_event"], "polymarket_event": c["polymarket_event"],
                       "polymarket_id": c["polymarket_id"], "pair_by": by, "n_pairs": len(kept),
                       "kalshi_title": c["kalshi"]["title"], "polymarket_title": c["polymarket"]["title"],
                       "approx_day": anchor_day, "fed": XM.is_fed(c["kalshi"]["title"]),
                       "review_reason": p1[i]["reason"]})
        pairs += [{"kalshi_event": c["kalshi_event"], "kalshi_ticker": k, "polymarket_event": c["polymarket_event"],
                   "polymarket_condition_id": p, "pair_by": by} for k, p in kept]

    events.sort(key=lambda e: (e["approx_day"], e["kalshi_event"]))
    pairs.sort(key=lambda p: (p["kalshi_event"], p["kalshi_ticker"]))
    for path, rows in ((ROOT / "bars/sources/resolved_matches.csv", events),
                       (ROOT / "bars/sources/resolved_outcome_pairs.csv", pairs)):
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["empty"])
            w.writeheader()
            w.writerows(rows)

    # Census (stage 2): counts only.
    days = Counter(e["approx_day"] for e in events)
    pairs_per_day = Counter()
    for e in events:
        pairs_per_day[e["approx_day"]] += e["n_pairs"]
    census = {
        "candidates_proposed": sum(1 for _ in open(ROOT / "data/xv/candidates.jsonl")),
        "candidates_reviewable_after_outcome_rule": len(allc),
        "pass1_matches": sum(1 for r in p1.values() if r["decision"] == "match"),
        "pass2_reviewed": len(p2),
        "matched_events": len(events),
        "outcome_pairs": len(pairs),
        "independent_days_approx": len(days),
        "pair_by": dict(Counter(e["pair_by"] for e in events)),
        "fed_events": sum(e["fed"] for e in events),
        "by_year": dict(Counter(e["approx_day"][:4] for e in events)),
        "busiest_days": [{"day": d, "outcome_pairs": n} for d, n in pairs_per_day.most_common(5)],
        "log": dict(log),
        "note": ("Counts only: no prices, volumes or outcomes were used. Days are approximate "
                 "(earlier of the two listed dates); stage 3 recomputes them from scheduled closes, "
                 "and eligibility filters (5 trades, undecided price) will remove some pairs."),
    }
    (ROOT / "reports/xv_census.json").write_text(json.dumps(census, indent=2))
    print(json.dumps(census, indent=2))


if __name__ == "__main__":
    main()
