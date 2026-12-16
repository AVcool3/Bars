"""Claim benchmark, final step: run the verifier on labelled claims and score it.

Follows docs/BENCHMARK_PROTOCOL.md sections 4-5:

  * input per sentence = the sentence, the ADJUDICATED venue + market id, and
    stated_as_of = publication time (noon US Eastern when only a date is shown);
  * the verifier runs "as of" that time (bars/api/verify_fetchers.historical);
  * flagged = verdict "needs_correction"; "cannot_verify" counts as NOT flagged;
  * recall = flagged errors / errors; false-alarm rate = flagged correct / correct;
  * 95% CIs by bootstrap over ARTICLES (5,000 draws, seed 0).

Commands:
    python scripts/run_benchmark.py run dev       # any number of times while tuning
    python scripts/run_benchmark.py freeze        # record sha256 of the verifier files
    python scripts/run_benchmark.py run test      # ONCE, only after freeze, refuses to repeat
    python scripts/run_benchmark.py run-injected dev|test   # supplementary injected errors (same rules)
    python scripts/run_benchmark.py score dev|test  # recompute metrics from saved outputs

Outputs: benchmark/verifier_<split>.jsonl (one verifier result per claim) and
reports/benchmark_<split>.json (metrics).
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CLAIMS = ROOT / "benchmark/claims.jsonl"
LABELS = ROOT / "benchmark/labels.jsonl"          # adjudicated, one line per claim
FREEZE = ROOT / "benchmark/verifier_freeze.json"
FROZEN_FILES = ["bars/verify.py", "bars/history.py", "bars/api/verify_fetchers.py"]
ERROR_LABELS = ("wrong_contract", "wrong_venue", "stale", "wrong_number")
B, SEED = 5000, 0


# --- small helpers -------------------------------------------------------------------

def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def reference_time(claim: dict) -> float:
    """Publication time if a time is shown, else noon US Eastern on the publication date."""
    from bars import history as H
    t = H.parse_when(claim["published_at"])[0]
    if claim["time_shown"]:
        return t
    # The publication DAY is the US-Eastern calendar date (04:15 UTC on the 27th
    # is 23:15 ET on the 26th), then noon ET on that day.
    day = datetime.fromtimestamp(t, H.ET).date().isoformat()
    return H.parse_when(day)[0]


def checked_time(claim: dict, label: dict) -> tuple[float, bool]:
    """The time the checker is given, and whether the sentence dates its number
    to an EARLIER time (protocol change log, "during labelling").

    The time is the adjudicated label's reference_time: the publication time,
    noon ET on the publication day as printed on the page when only a date is
    shown, or the earlier time the sentence names. (Pages print their own date;
    the metadata time can fall on the neighbouring day in UTC or ET, so the
    labellers' reading of the page is used.) Without a reference_time, the
    protocol default from the claim record is used.

    "Dated" = the reference date is neither the UTC nor the US-Eastern date of
    the publication time."""
    from bars import history as H
    pub = H.parse_when(claim["published_at"])[0]
    rt = label.get("reference_time")
    if not rt:
        return reference_time(claim), False
    t = H.parse_when(rt)[0]
    ref_day = rt[:10] if len(rt) == 10 else datetime.fromtimestamp(t, H.ET).date().isoformat()
    pub_days = {datetime.fromtimestamp(pub, timezone.utc).date().isoformat(),
                datetime.fromtimestamp(pub, H.ET).date().isoformat()}
    if ref_day in pub_days and len(rt) > 10 and abs(t - pub) > 3600 and claim["time_shown"]:
        return t, True       # same day but an earlier named time ("as of 3 p.m.", "until the poll dropped")
    return t, ref_day not in pub_days


def is_date_only(claim: dict, label: dict, dated: bool) -> bool:
    """Was only a DATE given for the time the number is about? Then the price check
    uses that day and the day before (protocol §3). True for a date-only page, and
    for a sentence dated to a day without a time, which labels record as a bare
    date or as noon US Eastern (the protocol's convention)."""
    from bars import history as H
    rt = label.get("reference_time") or ""
    if len(rt) == 10:
        return True
    if not dated:
        return not claim["time_shown"]
    t = H.parse_when(rt)[0]
    d = datetime.fromtimestamp(t, H.ET)
    return (d.hour, d.minute, d.second) == (12, 0, 0)


def sha(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


# --- metrics (pure; tested in tests/test_run_benchmark.py) -----------------------------

def rows_for_scoring(claims: list[dict], labels: dict, results: dict) -> list[dict]:
    """Join claim + adjudicated label + verifier verdict. Unidentifiable claims are kept
    (for the unidentifiable count) but are not in any rate."""
    out = []
    for c in claims:
        lab = labels.get(c["id"])
        if lab is None:
            continue
        r = results.get(c["id"]) or {}
        out.append({"id": c["id"], "url": c["url"], "topic": c["topic"], "sponsored": c.get("sponsored", False),
                    "dated": bool(r.get("dated")), "label": lab["primary_label"], "verdict": r.get("verdict")})
    return out


def rates(rows: list[dict]) -> dict:
    ident = [r for r in rows if r["label"] != "unidentifiable"]
    errs = [r for r in ident if r["label"] in ERROR_LABELS]
    good = [r for r in ident if r["label"] == "correct"]

    def frac(num, den):
        return None if den == 0 else num / den
    return {
        "n": len(rows), "identifiable": len(ident), "unidentifiable": len(rows) - len(ident),
        "errors": len(errs), "correct": len(good),
        "error_rate": frac(len(errs), len(ident)),
        "recall": frac(sum(r["verdict"] == "needs_correction" for r in errs), len(errs)),
        "false_alarm_rate": frac(sum(r["verdict"] == "needs_correction" for r in good), len(good)),
        "cannot_verify_rate": frac(sum(r["verdict"] == "cannot_verify" for r in ident), len(ident)),
    }


def bootstrap(rows: list[dict], keys=("error_rate", "recall", "false_alarm_rate", "cannot_verify_rate"),
              b: int = B, seed: int = SEED) -> dict:
    """95% percentile CIs, resampling ARTICLES (all of an article's sentences together)."""
    by_url: dict[str, list[dict]] = {}
    for r in rows:
        by_url.setdefault(r["url"], []).append(r)
    urls = sorted(by_url)
    rng = np.random.default_rng(seed)
    draws = {k: [] for k in keys}
    for _ in range(b):
        pick = rng.integers(0, len(urls), len(urls))
        sample = [r for i in pick for r in by_url[urls[i]]]
        m = rates(sample)
        for k in keys:
            if m[k] is not None:
                draws[k].append(m[k])
    return {k: (None if not v else [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))])
            for k, v in draws.items()}


def summarise(rows: list[dict]) -> dict:
    out = rates(rows)
    out["ci95"] = bootstrap(rows)
    out["by_label"] = {}
    for lab in ERROR_LABELS + ("correct", "unidentifiable"):
        sub = [r for r in rows if r["label"] == lab]
        out["by_label"][lab] = {"n": len(sub),
                                "flagged": sum(r["verdict"] == "needs_correction" for r in sub),
                                "cannot_verify": sum(r["verdict"] == "cannot_verify" for r in sub)}
    out["by_topic"] = {t: rates([r for r in rows if r["topic"] == t]) for t in sorted({r["topic"] for r in rows})}
    out["sponsored"] = rates([r for r in rows if r["sponsored"]])
    out["dated_earlier_time"] = rates([r for r in rows if r.get("dated")])
    out["not_dated"] = rates([r for r in rows if not r.get("dated")])
    out["bar"] = {"recall_min": 0.70, "false_alarm_max": 0.20,
                  "met": (out["recall"] is not None and out["false_alarm_rate"] is not None
                          and out["recall"] >= 0.70 and out["false_alarm_rate"] <= 0.20)}
    return out


# --- commands ------------------------------------------------------------------------------

def run(split: str, injected: bool = False) -> None:
    """Run the verifier on one split. injected=True runs the supplementary
    injected-error copies (benchmark/injected.jsonl) instead of the real sentences."""
    from bars import verify as V
    from bars.api import verify_fetchers as VF

    out_path = ROOT / f"benchmark/verifier_{'injected_' if injected else ''}{split}.jsonl"
    if split == "test":
        if not FREEZE.exists():
            sys.exit("Freeze the verifier first: python scripts/run_benchmark.py freeze")
        frozen = json.loads(FREEZE.read_text())["sha256"]
        now_sha = {f: sha(f) for f in FROZEN_FILES}
        if frozen != now_sha:
            sys.exit(f"Verifier files changed since freeze:\n{frozen}\n{now_sha}")
        if out_path.exists():
            sys.exit("The test set has already been run once; the protocol allows only one run.")
    by_id = {c["id"]: c for c in read_jsonl(CLAIMS)}
    labels = {x["id"]: x for x in read_jsonl(LABELS)}
    if injected:
        # Each copy is checked exactly like its source sentence: same market, same time.
        items = [(dict(by_id[r["source_id"]], id=r["id"], sentence=r["sentence"]), labels[r["source_id"]])
                 for r in read_jsonl(ROOT / "benchmark/injected.jsonl") if r["split"] == split]
    else:
        items = [(c, labels[c["id"]]) for c in by_id.values() if c["split"] == split]
    with out_path.open("w", encoding="utf-8") as fh:
        for c, lab in items:
            rec = {"id": c["id"]}
            if lab["primary_label"] == "unidentifiable" or not lab.get("market_id"):
                rec.update(verdict=None, skipped="unidentifiable")
            else:
                t, dated = checked_time(c, lab)
                rec["dated"] = dated
                as_of = datetime.fromtimestamp(t, timezone.utc).isoformat()
                try:
                    date_only = is_date_only(c, lab, dated)
                    rec["date_only"] = date_only
                    res = V.verify(lab["venue"], lab["market_id"], VF.historical(t, date_only), claim=c["sentence"],
                                   stated_as_of=as_of, now=t)
                    rec.update(verdict=res["verdict"], headline=res.get("headline"),
                               checks=[{k: ch[k] for k in ("id", "status", "detail")} for ch in res["checks"]],
                               stated_probability=res.get("stated_probability"), quote=res.get("quote"))
                except Exception as e:                      # recorded, counted as not flagged
                    rec.update(verdict="cannot_verify", error=f"{type(e).__name__}: {e}")
            fh.write(json.dumps(rec, default=str) + "\n")
            fh.flush()
            print(c["id"], rec.get("verdict"), flush=True)
    score(split)


def score(split: str) -> dict:
    claims = [c for c in read_jsonl(CLAIMS) if c["split"] == split]
    labels = {x["id"]: x for x in read_jsonl(LABELS)}
    results = {x["id"]: x for x in read_jsonl(ROOT / f"benchmark/verifier_{split}.jsonl")}
    summary = summarise(rows_for_scoring(claims, labels, results))
    summary["split"] = split
    inj_path = ROOT / f"benchmark/verifier_injected_{split}.jsonl"
    if inj_path.exists():
        inj = {x["id"]: x for x in read_jsonl(ROOT / "benchmark/injected.jsonl") if x["split"] == split}
        res = {x["id"]: x for x in read_jsonl(inj_path)}
        rows = [{"id": i, "url": r["url"], "topic": r["topic"], "label": "wrong_number",
                 "verdict": (res.get(i) or {}).get("verdict")} for i, r in inj.items()]
        m = rates(rows)
        summary["injected_supplementary"] = {"n": m["errors"], "recall": m["recall"],
                                             "cannot_verify_rate": m["cannot_verify_rate"],
                                             "ci95": bootstrap(rows, keys=("recall",))}
    if split == "test":
        summary["frozen_sha256"] = json.loads(FREEZE.read_text())["sha256"]
    p = ROOT / f"reports/benchmark_{split}.json"
    p.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: summary[k] for k in ("n", "identifiable", "errors", "correct", "error_rate", "recall",
                                              "false_alarm_rate", "cannot_verify_rate", "ci95", "bar")}, indent=1))
    return summary


def freeze() -> None:
    FREEZE.write_text(json.dumps({"frozen_at": datetime.now().astimezone().isoformat(),
                                  "sha256": {f: sha(f) for f in FROZEN_FILES}}, indent=2) + "\n")
    print(FREEZE.read_text())


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "run" and len(sys.argv) > 2:
        run(sys.argv[2])
    elif cmd == "run-injected" and len(sys.argv) > 2:
        run(sys.argv[2], injected=True)
    elif cmd == "score" and len(sys.argv) > 2:
        score(sys.argv[2])
    elif cmd == "freeze":
        freeze()
    else:
        sys.exit(__doc__)
