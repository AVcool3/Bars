"""Claim benchmark 2: run and score the checker with each sentence reader.

Follows docs/BENCHMARK2_PROTOCOL.md. Two readers are compared on the SAME
sentences, the same markets and the same historical prices:

    rules  the regular expressions in bars/verify.py (benchmark 1's behaviour)
    llm    bars/claim_reader.py: Claude reads the sentence into fixed fields

Usage (from the repo root):
    python scripts/run_benchmark2.py run dev rules
    python scripts/run_benchmark2.py run dev llm          # needs ANTHROPIC_API_KEY
    python scripts/run_benchmark2.py run-injected dev llm
    python scripts/run_benchmark2.py score dev
    python scripts/run_benchmark2.py freeze               # after the last dev change
    python scripts/run_benchmark2.py run test rules       # ONCE per reader, after freeze
    python scripts/run_benchmark2.py run test llm
    python scripts/run_benchmark2.py run-injected test rules|llm
    python scripts/run_benchmark2.py score test

  Post-hoc (benchmark 1's sentences, which the reader was designed after):
    python scripts/run_benchmark2.py posthoc dev|test|injected-dev|injected-test

Outputs: benchmark2/verifier_<reader>_<split>.jsonl, benchmark2/verifier_injected_<reader>_<split>.jsonl,
reports/benchmark2_<split>.json, and benchmark/posthoc_reader_*.jsonl for post-hoc runs.
The model's readings are cached in benchmark2/reader_cache.jsonl (committed), so
scores can be recomputed without calling the model again.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import run_benchmark as RB  # noqa: E402  (benchmark 1's timing + metric helpers)

BENCH = ROOT / "benchmark2"
CLAIMS = BENCH / "claims.jsonl"
LABELS = BENCH / "labels.jsonl"
FREEZE = BENCH / "verifier_freeze.json"
CACHE = BENCH / "reader_cache.jsonl"
FROZEN_FILES = ["bars/claim_reader.py", "bars/verify.py", "bars/history.py", "bars/api/verify_fetchers.py"]
READERS = ("rules", "llm")
NUM_TOL = 0.005          # reading accuracy: within 0.5 points (protocol §4)
B, SEED = 5000, 0


# --- reading accuracy (pure; tested in tests/test_run_benchmark2.py) ---------------------

def reading_right(stated: float | None, bound: str | None, label: dict, check_bound: bool = True) -> bool:
    """Is a reader's number (0-1 scale) and bound the labelled one? Both null counts as right."""
    truth = label.get("stated_probability")
    if truth is None or stated is None:
        num_ok = truth is None and stated is None
    else:
        num_ok = abs(float(stated) - float(truth)) <= NUM_TOL + 1e-9
    if not check_bound:
        return num_ok
    return num_ok and (bound or "exact") == (label.get("stated_bound") or "exact")


def paired_rows(claims: list[dict], labels: dict, results: dict[str, dict], check_bound: bool = True) -> list[dict]:
    """One row per identifiable sentence: whether each reader read it right, plus verdicts."""
    out = []
    for c in claims:
        lab = labels.get(c["id"])
        if not lab or lab["primary_label"] == "unidentifiable":
            continue
        # Protocol §1 change log: a sentence that states a range ("mid-50s",
        # "54-65%") has no single right number, so it is left out of reading
        # accuracy. It still counts in the end-to-end measures.
        if lab.get("stated_range"):
            continue
        row = {"id": c["id"], "url": c["url"], "label": lab["primary_label"]}
        for r in READERS:
            res = (results.get(r) or {}).get(c["id"])
            if res is None:
                continue
            rd = res.get("reading") or {}
            row[f"{r}_right"] = reading_right(res.get("stated_probability"),
                                              {"at_least": "at_least", "at_most": "at_most"}.get(rd.get("bound"), "exact"),
                                              lab, check_bound)
            row[f"{r}_verdict"] = res.get("verdict")
        out.append(row)
    return out


def accuracy_with_ci(rows: list[dict], b: int = B, seed: int = SEED) -> dict:
    """Each reader's reading accuracy and the paired difference (llm - rules), with
    95% CIs resampling ARTICLES. Only sentences both readers were run on count."""
    both = [r for r in rows if "rules_right" in r and "llm_right" in r]
    if not both:
        return {"n": 0}
    acc = lambda rs, k: sum(r[k] for r in rs) / len(rs)
    by_url: dict[str, list[dict]] = {}
    for r in both:
        by_url.setdefault(r["url"], []).append(r)
    urls = sorted(by_url)
    rng = np.random.default_rng(seed)
    draws = {"rules": [], "llm": [], "diff": []}
    for _ in range(b):
        s = [r for i in rng.integers(0, len(urls), len(urls)) for r in by_url[urls[i]]]
        a_r, a_l = acc(s, "rules_right"), acc(s, "llm_right")
        draws["rules"].append(a_r), draws["llm"].append(a_l), draws["diff"].append(a_l - a_r)
    ci = {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in draws.items()}
    return {"n": len(both), "rules": acc(both, "rules_right"), "llm": acc(both, "llm_right"),
            "diff": acc(both, "llm_right") - acc(both, "rules_right"), "ci95": ci,
            "llm_only_right": [r["id"] for r in both if r["llm_right"] and not r["rules_right"]],
            "rules_only_right": [r["id"] for r in both if r["rules_right"] and not r["llm_right"]],
            "both_wrong": [r["id"] for r in both if not r["rules_right"] and not r["llm_right"]]}


def bar(acc: dict, e2e: dict, inj: dict) -> dict:
    """The adoption bar of protocol §4, all three conditions."""
    llm, rules = e2e.get("llm") or {}, e2e.get("rules") or {}
    li, ri = (inj.get("llm") or {}).get("recall"), (inj.get("rules") or {}).get("recall")
    c1 = acc.get("n", 0) > 0 and acc["ci95"]["diff"][0] > 0
    c2 = llm.get("false_alarm_rate") is not None and llm["false_alarm_rate"] <= 0.10
    c3 = li is not None and li >= 0.90 and (ri is None or li >= ri - 0.05)
    return {"reading_better": c1, "false_alarms_ok": c2, "injected_recall_ok": c3, "met": bool(c1 and c2 and c3)}


# --- running -------------------------------------------------------------------------------

def _out(split: str, reader: str, injected: bool) -> Path:
    return BENCH / f"verifier_{'injected_' if injected else ''}{reader}_{split}.jsonl"


def _items(claims_path: Path, labels_path: Path, injected_path: Path | None, split: str):
    by_id = {c["id"]: c for c in RB.read_jsonl(claims_path)}
    labels = {x["id"]: x for x in RB.read_jsonl(labels_path)}
    if injected_path is not None:
        return [(dict(by_id[r["source_id"]], id=r["id"], sentence=r["sentence"]), labels[r["source_id"]])
                for r in RB.read_jsonl(injected_path) if r["split"] == split]
    return [(c, labels[c["id"]]) for c in by_id.values() if c["split"] == split]


def _check_one(c: dict, lab: dict, reader: str) -> dict:
    """Run the verifier on one sentence exactly as benchmark 1 did, with the chosen reader."""
    from bars import claim_reader as CR
    from bars import verify as V
    from bars.api import verify_fetchers as VF

    rec = {"id": c["id"], "reader": reader}
    if lab["primary_label"] == "unidentifiable" or not lab.get("market_id"):
        rec.update(verdict=None, skipped="unidentifiable")
        return rec
    t, dated = RB.checked_time(c, lab)
    date_only = RB.is_date_only(c, lab, dated)
    rec.update(dated=dated, date_only=date_only)
    as_of = datetime.fromtimestamp(t, timezone.utc).isoformat()
    t0 = time.time()
    if reader == "llm":
        # strict: a missing key or a refusal stops the run instead of silently using the rules.
        read = CR.reader_for(published=c.get("published_at"), strict=True, cache=CACHE)
        res = V.verify(lab["venue"], lab["market_id"], VF.historical(t, date_only), claim=c["sentence"],
                       stated_as_of=as_of, now=t, reader=read)
    else:
        res = V.verify(lab["venue"], lab["market_id"], VF.historical(t, date_only), claim=c["sentence"],
                       stated_as_of=as_of, now=t)
        res["reading"] = CR.rules_reading(c["sentence"])       # recorded for reading accuracy only
    rec.update(verdict=res["verdict"], headline=res.get("headline"),
               checks=[{k: ch[k] for k in ("id", "status", "detail")} for ch in res["checks"]],
               stated_probability=res.get("stated_probability"), quote=res.get("quote"),
               reading=res.get("reading"), seconds=round(time.time() - t0, 2))
    return rec


def run(split: str, reader: str, injected: bool = False, *, claims_path=CLAIMS, labels_path=LABELS,
        injected_path=None, out_path: Path | None = None, guard: bool = True) -> None:
    if reader not in READERS:
        sys.exit(f"reader must be one of {READERS}")
    out_path = out_path or _out(split, reader, injected)
    if guard and split == "test":
        if not FREEZE.exists():
            sys.exit("Freeze first: python scripts/run_benchmark2.py freeze")
        frozen = json.loads(FREEZE.read_text())["sha256"]
        now_sha = {f: RB.sha(f) for f in FROZEN_FILES}
        if frozen != now_sha:
            sys.exit(f"Frozen files changed since freeze:\n{frozen}\n{now_sha}")
        if out_path.exists():
            sys.exit("This reader has already been run on test; the protocol allows one run.")
    if injected and injected_path is None:
        injected_path = BENCH / "injected.jsonl"
    items = _items(claims_path, labels_path, injected_path if injected else None, split)
    with out_path.open("w", encoding="utf-8") as fh:
        for c, lab in items:
            try:
                rec = _check_one(c, lab, reader)
            except Exception as e:
                if reader == "llm" and type(e).__name__ in ("ReaderError", "AuthenticationError",
                                                            "PermissionDeniedError", "APIConnectionError"):
                    out_path.unlink(missing_ok=True)       # a half run is not a run
                    sys.exit(f"Model reader failed on {c['id']}: {type(e).__name__}: {e}")
                rec = {"id": c["id"], "reader": reader, "verdict": "cannot_verify", "error": f"{type(e).__name__}: {e}"}
            fh.write(json.dumps(rec, default=str) + "\n")
            fh.flush()
            print(c["id"], reader, rec.get("verdict"), rec.get("stated_probability"), flush=True)


def score(split: str) -> dict:
    claims = [c for c in RB.read_jsonl(CLAIMS) if c["split"] == split]
    labels = {x["id"]: x for x in RB.read_jsonl(LABELS)}
    results, e2e, inj = {}, {}, {}
    for r in READERS:
        p = _out(split, r, False)
        if p.exists():
            results[r] = {x["id"]: x for x in RB.read_jsonl(p)}
            e2e[r] = RB.summarise(RB.rows_for_scoring(claims, labels, results[r]))
        pi = _out(split, r, True)
        if pi.exists() and (BENCH / "injected.jsonl").exists():
            src = {x["id"]: x for x in RB.read_jsonl(BENCH / "injected.jsonl") if x["split"] == split}
            res = {x["id"]: x for x in RB.read_jsonl(pi)}
            rows = [{"id": i, "url": x["url"], "topic": x["topic"], "label": "wrong_number",
                     "verdict": (res.get(i) or {}).get("verdict")} for i, x in src.items()]
            m = RB.rates(rows)
            inj[r] = {"n": m["errors"], "recall": m["recall"], "ci95": RB.bootstrap(rows, keys=("recall",))}
    acc = accuracy_with_ci(paired_rows(claims, labels, results))
    summary = {"split": split, "reading_accuracy": acc, "end_to_end": e2e, "injected": inj,
               "bar": bar(acc, e2e, inj)}
    # cost/time of the model reader (cache lines carry no usage; seconds per sentence is recorded)
    if "llm" in results:
        secs = [x.get("seconds") for x in results["llm"].values() if x.get("seconds") is not None]
        srcs = [((x.get("reading") or {}).get("source"), (x.get("reading") or {}).get("model"))
                for x in results["llm"].values() if x.get("reading")]
        summary["llm_reader"] = {"median_seconds": float(np.median(secs)) if secs else None,
                                 "sources": {f"{s}|{m}": srcs.count((s, m)) for s, m in set(srcs)}}
    if split == "test" and FREEZE.exists():
        summary["frozen_sha256"] = json.loads(FREEZE.read_text())["sha256"]
    (ROOT / f"reports/benchmark2_{split}.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
    print(json.dumps({"reading_accuracy": {k: acc.get(k) for k in ("n", "rules", "llm", "diff", "ci95")},
                      "false_alarms": {r: (e2e.get(r) or {}).get("false_alarm_rate") for r in READERS},
                      "recall": {r: (e2e.get(r) or {}).get("recall") for r in READERS},
                      "injected_recall": {r: (inj.get(r) or {}).get("recall") for r in READERS},
                      "bar": summary["bar"]}, indent=1))
    return summary


def freeze() -> None:
    FREEZE.write_text(json.dumps({"frozen_at": datetime.now().astimezone().isoformat(),
                                  "sha256": {f: RB.sha(f) for f in FROZEN_FILES}}, indent=2) + "\n")
    print(FREEZE.read_text())


def posthoc(which: str) -> None:
    """Benchmark 1's sentences with the model reader. POST-HOC: the reader was designed
    after seeing benchmark 1's test failures, so this is not a fair test of it."""
    injected = which.startswith("injected-")
    split = which.replace("injected-", "")
    out = ROOT / f"benchmark/posthoc_reader_{'injected_' if injected else ''}{split}.jsonl"
    run(split, "llm", injected, claims_path=ROOT / "benchmark/claims.jsonl",
        labels_path=ROOT / "benchmark/labels.jsonl",
        injected_path=ROOT / "benchmark/injected.jsonl" if injected else None, out_path=out, guard=False)
    claims = [c for c in RB.read_jsonl(ROOT / "benchmark/claims.jsonl") if c["split"] == split]
    labels = {x["id"]: x for x in RB.read_jsonl(ROOT / "benchmark/labels.jsonl")}
    if not injected:
        old = {x["id"]: x for x in RB.read_jsonl(ROOT / f"benchmark/verifier_{split}.jsonl")}
        new = {x["id"]: x for x in RB.read_jsonl(out)}
        rows = paired_rows(claims, labels, {"rules": old, "llm": new}, check_bound=False)
        summary = {"posthoc": True, "split": split,
                   "number_reading_accuracy": accuracy_with_ci(rows),
                   "rules": RB.summarise(RB.rows_for_scoring(claims, labels, old)),
                   "llm": RB.summarise(RB.rows_for_scoring(claims, labels, new))}
        (ROOT / f"reports/benchmark1_posthoc_reader_{split}.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "run":
        run(a[1], a[2])
    elif len(a) == 3 and a[0] == "run-injected":
        run(a[1], a[2], injected=True)
    elif len(a) == 2 and a[0] == "score":
        score(a[1])
    elif len(a) == 1 and a[0] == "freeze":
        freeze()
    elif len(a) == 2 and a[0] == "posthoc":
        posthoc(a[1])
    else:
        sys.exit(__doc__)
