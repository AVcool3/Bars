"""Claim benchmark, supplementary: build the injected-error set (protocol change log,
"after labelling, before any verifier run").

For every sentence labelled `correct` (and not spanning several buckets), make one
copy whose judged number is moved by 15 points: down if it is >= 50%, up
otherwise. The copy is kept only if

  * the number appears exactly once in the sentence (so the edit is unambiguous),
  * the new number is outside the label's tolerance interval
    [lowest price seen - 2 pts, highest price seen + 2 pts], using every price
    the label recorded (bid/ask/last, 6 h window, the day and previous day, the
    72 h before), so the copy is a `wrong_number` by construction.

Built from benchmark/claims.jsonl + benchmark/labels.jsonl only (never the
verifier). Output: benchmark/injected.jsonl.

    python scripts/bench_perturb.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Benchmark 2 reuses this script with BARS_BENCH_DIR=benchmark2.
BENCH = __import__("os").environ.get("BARS_BENCH_DIR", "benchmark")
SHIFT = 0.15
TOL = 0.02
PRICE_KEYS = ("bid", "ask", "last", "window_low", "window_high", "day_low", "day_high",
              "prev_day_low", "prev_day_high", "prior72_low", "prior72_high")
# A number followed by a probability unit: "64%", "64 percent", "64 per cent", "64¢", "64 cents".
UNIT = r"(\s*%|\s*per\s?cent\b|\s*¢|\s*cents?\b)"
BOUND = re.compile(r"\b(more than|over|above|at least|greater than|higher than|upwards of|north of|"
                   r"less than|under|below|at most|lower than|south of)\s*$", re.I)


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def number_spans(sentence: str, p: float) -> list[re.Match]:
    """Places where the stated probability (as a percent, e.g. 64 or 25.2) is written with a unit."""
    pct = round(p * 100, 1)
    forms = {f"{pct:g}", f"{pct:.1f}"} | ({f"{int(round(pct))}"} if abs(pct - round(pct)) < 1e-9 else set())
    pat = r"(?<![\d.])(" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)) + r")" + UNIT
    return list(re.finditer(pat, sentence, flags=re.I))


def interval(evidence: dict) -> tuple[float, float] | None:
    vals = [float(evidence[k]) for k in PRICE_KEYS if isinstance(evidence.get(k), (int, float))]
    return (min(vals) - TOL, max(vals) + TOL) if vals else None


def injected_value(p: float) -> float:
    q = p - SHIFT if p >= 0.5 else p + SHIFT
    return round(min(max(q, 0.01), 0.99), 2)


def build(claims: list[dict], labels: dict) -> tuple[list[dict], dict]:
    out, skipped = [], {"not_correct": 0, "spans_buckets": 0, "number_not_unique": 0,
                        "no_evidence": 0, "inside_interval": 0}
    for c in claims:
        lab = labels.get(c["id"])
        if not lab or lab["primary_label"] != "correct":
            skipped["not_correct"] += 1
            continue
        if lab.get("spans_buckets"):
            skipped["spans_buckets"] += 1
            continue
        p = lab.get("stated_probability")
        spans = number_spans(c["sentence"], p) if isinstance(p, (int, float)) else []
        if len(spans) != 1:
            skipped["number_not_unique"] += 1
            continue
        iv = interval(lab.get("evidence") or {})
        if iv is None:
            skipped["no_evidence"] += 1
            continue
        q = injected_value(p)
        if iv[0] <= q <= iv[1]:
            skipped["inside_interval"] += 1
            continue
        m = spans[0]
        # A bound ("more than 80%", "below 20%") stays TRUE when moved the other
        # way, so such copies would not be errors: skip them.
        if BOUND.search(c["sentence"][:m.start(1)]):
            skipped["bound"] = skipped.get("bound", 0) + 1
            continue
        new_num = f"{q * 100:g}"
        sentence = c["sentence"][:m.start(1)] + new_num + c["sentence"][m.end(1):]
        out.append({"id": c["id"] + "i", "source_id": c["id"], "split": c["split"], "url": c["url"],
                    "topic": c["topic"], "sentence": sentence, "original_probability": p,
                    "injected_probability": q, "label": "wrong_number"})
    return out, skipped


def main() -> None:
    claims = read_jsonl(ROOT / BENCH / "claims.jsonl")
    labels = {x["id"]: x for x in read_jsonl(ROOT / BENCH / "labels.jsonl")}
    rows, skipped = build(claims, labels)
    (ROOT / BENCH / "injected.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(json.dumps({"injected": len(rows), "dev": sum(r["split"] == "dev" for r in rows),
                      "test": sum(r["split"] == "test" for r in rows), "skipped": skipped}, indent=1))


if __name__ == "__main__":
    main()
