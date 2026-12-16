"""Claim benchmark, step 1: turn the collectors' raw files into benchmark/claims.jsonl.

Follows docs/BENCHMARK_PROTOCOL.md sections 1-2 exactly:
  * drop exact duplicates and sentences that fail the inclusion rules
    (EXCLUDE below lists each one and why; decided from the sentence and the
    collector's notes only, never from prices or the verifier),
  * keep at most 3 per article (the collectors already capped this),
  * if more than 120 remain, sample 120 at random with seed 2026,
  * split ARTICLES (URLs) 30% dev / 70% test with seed 2026.

Each claim gets a stable id (c001...) in a fixed order (url, then sentence)
so re-running gives the same file.

Usage:
    python scripts/bench_assemble.py RAW_DIR      # RAW_DIR holds collect_*.jsonl
"""
from __future__ import annotations

import glob
import json
import random
import sys
from pathlib import Path

import os

# Benchmark 2 reuses this script: BARS_BENCH_DIR=benchmark2 BARS_BENCH_SEED=2027
# BARS_BENCH_ID_PREFIX=n (docs/BENCHMARK2_PROTOCOL.md sections 1-2).
BENCH = os.environ.get("BARS_BENCH_DIR", "benchmark")
SEED = int(os.environ.get("BARS_BENCH_SEED", "2026"))
ID_PREFIX = os.environ.get("BARS_BENCH_ID_PREFIX", "c")
TARGET = 120
DEV_SHARE = 0.30
OUT = Path(f"{BENCH}/claims.jsonl")


def earlier_benchmark() -> tuple[set[str], set[str]]:
    """URLs and sentences already used by benchmark 1 (empty when building benchmark 1)."""
    if BENCH == "benchmark":
        return set(), set()
    urls = {u.strip() for u in Path(f"{BENCH}/exclude_urls.txt").read_text().splitlines() if u.strip()}
    sents = {" ".join(json.loads(l)["sentence"].split())
             for l in Path("benchmark/claims.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    return urls, sents

# (url substring, sentence prefix, reason). Edit with care: every entry must be
# justified by the protocol text alone.
EXCLUDE = [
    ("kqed.org", "Prediction markets listing Becerra",
     "explains what a price means; does not report the market's price (protocol change log, 2026-12-16)"),
    # benchmark 2 (docs/BENCHMARK2_PROTOCOL.md change log, 2026-12-16, after collection)
    ("bangordailynews.com", "On Kalshi, Democrats went from 2-1 odds",
     "latest value is a word ('a tossup'), not a number"),
]

# Words in a collector's notes that mark a venue sponsorship / affiliate page.
SPONSOR_WORDS = ("sponsored by kalshi", "sponsored by polymarket", "labeled as sponsored",
                 "affiliate", "sponsored")


def load(raw_dir: str) -> list[dict]:
    rows = []
    for f in sorted(glob.glob(f"{raw_dir}/collect_*.jsonl")):
        collector = Path(f).stem.replace("collect_", "")
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                r["collector"] = collector
                rows.append(r)
    return rows


def main(raw_dir: str) -> None:
    rows = load(raw_dir)
    n_raw = len(rows)
    # 1. exact duplicates (same sentence text)
    seen, uniq = set(), []
    for r in rows:
        key = " ".join(r["sentence"].split())
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    # 2. protocol exclusions (+ for benchmark 2: articles and sentences benchmark 1 used)
    old_urls, old_sents = earlier_benchmark()
    kept, dropped = [], []
    for r in uniq:
        hit = next((why for u, pre, why in EXCLUDE if u in r["url"] and r["sentence"].startswith(pre)), None)
        if not hit and str(r.get("published_at", "")).strip().lower() in ("", "unknown", "none", "null"):
            hit = "no publication date on the page"
        if not hit and r["url"].strip() in old_urls:
            hit = "article already used by benchmark 1"
        if not hit and " ".join(r["sentence"].split()) in old_sents:
            hit = "sentence already in benchmark 1"
        (dropped if hit else kept).append((r, hit))
    kept = [r for r, _ in kept]
    # 3. at most 3 per article (in collection order)
    per, capped = {}, []
    for r in kept:
        per[r["url"]] = per.get(r["url"], 0) + 1
        if per[r["url"]] <= 3:
            capped.append(r)
    capped.sort(key=lambda r: (r["url"], r["sentence"]))
    # 4. sample down to TARGET if needed
    rng = random.Random(SEED)
    chosen = sorted(rng.sample(range(len(capped)), TARGET)) if len(capped) > TARGET else list(range(len(capped)))
    claims = [capped[i] for i in chosen]
    # 5. split articles
    urls = sorted({r["url"] for r in claims})
    rng2 = random.Random(SEED)
    rng2.shuffle(urls)
    n_dev = round(len(urls) * DEV_SHARE)
    dev_urls = set(urls[:n_dev])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for i, r in enumerate(claims, 1):
            rec = {"id": f"{ID_PREFIX}{i:03d}", "split": "dev" if r["url"] in dev_urls else "test",
                   "sentence": r["sentence"], "outlet": r["outlet"], "url": r["url"],
                   "published_at": r["published_at"], "time_shown": bool(r["time_shown"]),
                   "venue_named": r["venue_named"], "topic": r["topic"], "collector": r["collector"],
                   "sponsored": any(w in (r.get("notes") or "").lower() for w in SPONSOR_WORDS),
                   "notes": r.get("notes", "")}
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    summary = {"raw": n_raw, "after_dedupe": len(uniq), "excluded": [
        {"outlet": r["outlet"], "sentence": r["sentence"][:80], "reason": why} for r, why in dropped],
        "eligible": len(capped), "claims": len(claims), "articles": len(urls),
        "dev_articles": n_dev, "dev_claims": sum(r["url"] in dev_urls for r in claims),
        "test_claims": sum(r["url"] not in dev_urls for r in claims), "seed": SEED}
    Path(f"{BENCH}/selection.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else f"{BENCH}/raw")
