"""Study 2, stage 1: crawl metadata from both venues and propose candidate pairs.

Blind by construction: every record goes through the allowlists in
bars/xv_match.py before it is written, so no price, volume or result is ever
stored. Output (git-ignored, under data/xv/):

  kalshi_meta/<SERIES>.json   stripped settled markets per series (resumable)
  poly_events.json            stripped closed Polymarket events
  candidates.jsonl            proposed pairs with what a reviewer needs to read

Usage:
  .venv/bin/python scripts/xv_stage1.py crawl-kalshi
  .venv/bin/python scripts/xv_stage1.py crawl-poly
  .venv/bin/python scripts/xv_stage1.py pair
  .venv/bin/python scripts/xv_stage1.py prefilter   (outcome rule by code, then review batches)
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bars import xv_match as XM  # noqa: E402
from bars.data import kalshi_history as kh  # noqa: E402
from bars.data import polymarket as pm  # noqa: E402
from bars.data.kalshi import RestClient  # noqa: E402

OUT = ROOT / "data/xv"
# The pre-registered window (docs/PREREG_CROSSVENUE.md): anchor close 2024-01-01 .. 2026-12-13.
START, END = "2024-01-01", "2026-12-14"
POLY_TAGS = {2: "politics", 144: "elections", 102289: "midterms", 159: "fed"}
FED_TITLE = r"\bFed\b|FOMC|federal funds|Fed meeting"


def _unix(d: str) -> int:
    return int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp())


def crawl_kalshi(threads: int = 12) -> None:
    """Every settled market in the window, for politics/elections series and Fed series.

    Series that never traded (volume 0) are skipped: they cannot pass the
    5-trade eligibility rule anyway, and skipping them saves thousands of calls.
    """
    c = RestClient()
    st = kh.series_table(c)
    pol = st[st.category.isin(["Politics", "Elections"])]
    fed = st[st.category.isin(["Economics", "Financials"]) & st.title.str.contains(FED_TITLE, case=False, regex=True)]
    series = [s for s in list(pol.series) + list(fed.series)
              if float(st.loc[st.series == s, "volume"].iloc[0] or 0) > 0]
    d = OUT / "kalshi_meta"
    d.mkdir(parents=True, exist_ok=True)
    todo = [s for s in series if not (d / f"{s}.json").exists()]
    print(f"kalshi: {len(series)} series with volume, {len(todo)} to fetch", flush=True)
    start, end = _unix(START), _unix(END)

    def one(s):
        ms = kh.settled_markets(RestClient(), s, start, end)
        # /historical/markets ignores the close filter, so filter by the
        # scheduled expiry here (actual close times are not kept).
        keep = []
        for m in ms:
            t = XM._ts(m.get("expected_expiration_time") or m.get("close_time"))
            if t and start <= t < end:
                keep.append(XM.strip_kalshi(m, s))
        (d / f"{s}.json").write_text(json.dumps(keep))
        return len(keep)

    done = 0
    with ThreadPoolExecutor(threads) as ex:
        for i, n in enumerate(ex.map(one, todo), 1):
            done += n
            if i % 100 == 0:
                print(f"  {i}/{len(todo)} series, {done} markets", flush=True)
    print("KALSHI_DONE", flush=True)


def _months():
    y, m = 2024, 1
    while (y, m) < (2026, 13):
        nxt = (y + (m == 12), m % 12 + 1)
        yield f"{y}-{m:02d}-01T00:00:00Z", f"{nxt[0]}-{nxt[1]:02d}-01T00:00:00Z"
        y, m = nxt


def crawl_poly() -> None:
    """Closed events per tag, one calendar month at a time (Gamma stops paging
    at about 2,000 results per query, so whole-window queries were truncated)."""
    events = {}
    for tag, name in POLY_TAGS.items():
        for a, b in _months():
            for i in range(60):
                d = pm.get_json(f"{pm.GAMMA}/events", {"closed": "true", "tag_id": tag, "end_date_min": a,
                                                        "end_date_max": b, "limit": 50, "offset": i * 50})
                if not d:
                    break
                for e in d:
                    if START <= (e.get("endDate") or "")[:10] < END:
                        events[e["id"]] = XM.strip_poly_event(e)
                if len(d) < 50:
                    break
        print(f"polymarket: after tag {name}: {len(events)} events", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "poly_events.json").write_text(json.dumps(list(events.values())))
    print("POLY_DONE", flush=True)


def pair() -> None:
    markets = []
    for f in sorted((OUT / "kalshi_meta").glob("*.json")):
        markets += json.loads(f.read_text())
    kev = XM.kalshi_events(markets)
    pev = json.loads((OUT / "poly_events.json").read_text())
    cands = XM.candidates(kev, pev)
    kidx = {k["event_ticker"]: k for k in kev}
    pidx = {p["slug"]: p for p in pev}
    with open(OUT / "candidates.jsonl", "w") as f:
        for c in cands:
            k, p = kidx[c["kalshi_event"]], pidx[c["polymarket_event"]]
            f.write(json.dumps({
                **c,
                "kalshi": {"title": k["title"], "series": k["series"], "date": XM.utc_day(k["date"]),
                           "outcomes": k["outcomes"][:25], "n_outcomes": len(k["outcomes"]),
                           "rules": k["rules"][:700]},
                "polymarket": {"title": p["title"], "date": p["endDate"][:10],
                               "outcomes": [m.get("groupItemTitle") or m.get("question") for m in p["markets"]][:25],
                               "n_outcomes": len(p["markets"]),
                               "outcome_labels": sorted({str(m.get("outcomes")) for m in p["markets"]})[:3],
                               "rules": (p.get("description") or "")[:700]},
            }) + "\n")
    print(f"kalshi events {len(kev)}, polymarket events {len(pev)}, candidate pairs {len(cands)}, "
          f"kalshi events with >=1 candidate {len({c['kalshi_event'] for c in cands})}")


def prefilter() -> None:
    """Rules 4 and 5 applied by code: a candidate that yields no one-to-one
    Yes/No outcome pair under any pairing method cannot be a match, so only
    the rest go to human-style review. Then split them into 8 review batches
    (a Kalshi event's candidates are never split across batches)."""
    from collections import defaultdict
    km = defaultdict(list)
    for f in (OUT / "kalshi_meta").glob("*.json"):
        for m in json.loads(f.read_text()):
            km[m["event_ticker"]].append(m)
    pev = {p["slug"]: p for p in json.loads((OUT / "poly_events.json").read_text())}
    keep = []
    for line in open(OUT / "candidates.jsonl"):
        c = json.loads(line)
        ks, p = km[c["kalshi_event"]], pev[c["polymarket_event"]]
        opts = {}
        for by in ("name", "fed", "binary"):
            if by == "fed" and not (XM.is_fed(c["kalshi"]["title"]) and XM.is_fed(p["title"])):
                continue
            prs = XM.outcome_pairs(ks, p, by)
            if prs:
                opts[by] = len(prs)
        if opts:
            c["auto_pair_options"] = opts
            keep.append(c)
    keep.sort(key=lambda x: (x["kalshi_event"], -x["score"]))
    for i, x in enumerate(keep):
        x["id"] = f"c{i:04d}"
    rd = OUT / "review"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "all.json").write_text(json.dumps({x["id"]: x for x in keep}))
    batches, cur, target = [], [], len(keep) / 8
    for x in keep:
        if cur and len(cur) >= target and x["kalshi_event"] != cur[-1]["kalshi_event"] and len(batches) < 7:
            batches.append(cur)
            cur = []
        cur.append(x)
    batches.append(cur)
    fields = ("id", "kalshi_event", "polymarket_event", "days_apart", "auto_pair_options", "kalshi", "polymarket")
    for b, items in enumerate(batches, 1):
        with open(rd / f"batch{b}.jsonl", "w") as f:
            for x in items:
                f.write(json.dumps({k: x[k] for k in fields}) + "\n")
    print(f"reviewable: {len(keep)} in {len(batches)} batches")


if __name__ == "__main__":
    {"crawl-kalshi": crawl_kalshi, "crawl-poly": crawl_poly, "pair": pair,
     "prefilter": prefilter}[sys.argv[1]]()
