"""Claim benchmark: compare the two independent label passes (protocol section 3).

    python scripts/bench_agree.py PASS_A.jsonl PASS_B.jsonl

Writes benchmark/labels_passA.jsonl, benchmark/labels_passB.jsonl (copies),
benchmark/agreement.json (agreement rates + Cohen's kappa) and
benchmark/disagreements.jsonl (claims the adjudicator must decide: different
primary label OR different market).

Claims where both passes agree are copied straight into benchmark/labels.jsonl
(pass A's evidence kept); the adjudicator's decisions are added later with
--merge ADJ.jsonl.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Benchmark 2 reuses this script with BARS_BENCH_DIR=benchmark2.
BENCH = __import__("os").environ.get("BARS_BENCH_DIR", "benchmark")
B = ROOT / BENCH


def read(p) -> dict:
    out = {}
    for line in Path(p).read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[r["id"]] = r           # last line wins if a labeller rewrote one
    return out


def same_market(a: dict, b: dict) -> bool:
    if a.get("primary_label") == "unidentifiable" and b.get("primary_label") == "unidentifiable":
        return True
    return (a.get("venue"), (a.get("market_id") or "").lower()) == (b.get("venue"), (b.get("market_id") or "").lower())


# Benchmark 2's primary measure is reading accuracy, so the passes must also agree
# on the number the sentence states and on its bound (docs/BENCHMARK2_PROTOCOL.md §3-4).
READING_TRUTH = BENCH != "benchmark"


def same_reading(a: dict, b: dict) -> bool:
    pa, pb = a.get("stated_probability"), b.get("stated_probability")
    same_p = (pa is None and pb is None) or (pa is not None and pb is not None and abs(pa - pb) <= 0.005)
    return same_p and (a.get("stated_bound") or "exact") == (b.get("stated_bound") or "exact")


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa for two raters over categorical labels."""
    n = len(pairs)
    if n == 0:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n / n
    return None if pe == 1 else (po - pe) / (1 - pe)


def compare(A: dict, Bp: dict, ids: list[str]) -> tuple[dict, list[str]]:
    pairs = [(A[i]["primary_label"], Bp[i]["primary_label"]) for i in ids]
    both_ident = [i for i in ids if A[i]["primary_label"] != "unidentifiable"
                  and Bp[i]["primary_label"] != "unidentifiable"]
    err = lambda lab: "error" if lab not in ("correct", "unidentifiable") else lab
    dis = [i for i in ids if A[i]["primary_label"] != Bp[i]["primary_label"] or not same_market(A[i], Bp[i])
           or (READING_TRUTH and not same_reading(A[i], Bp[i]))]
    stats = {
        "claims": len(ids),
        "primary_label_agreement": sum(a == b for a, b in pairs) / len(ids),
        "primary_label_kappa": kappa(pairs),
        "error_vs_correct_agreement": sum(err(a) == err(b) for a, b in pairs) / len(ids),
        "error_vs_correct_kappa": kappa([(err(a), err(b)) for a, b in pairs]),
        "market_agreement_when_both_identified": (None if not both_ident else
                                                  sum(same_market(A[i], Bp[i]) for i in both_ident) / len(both_ident)),
        "both_identified": len(both_ident),
        "disagreements": len(dis),
        "stated_reading_agreement": (sum(same_reading(A[i], Bp[i]) for i in ids) / len(ids)) if READING_TRUTH else None,
        "pass_a_labels": dict(Counter(a for a, _ in pairs)),
        "pass_b_labels": dict(Counter(b for _, b in pairs)),
    }
    return stats, dis


def main(pa: str, pb: str) -> None:
    claims = [json.loads(x) for x in (B / "claims.jsonl").read_text().splitlines() if x.strip()]
    ids = [c["id"] for c in claims]
    A, Bp = read(pa), read(pb)
    missing = [i for i in ids if i not in A or i not in Bp]
    if missing:
        sys.exit(f"Missing labels for: {missing}")
    for name, d in (("labels_passA.jsonl", A), ("labels_passB.jsonl", Bp)):
        (B / name).write_text("".join(json.dumps(d[i], ensure_ascii=False) + "\n" for i in ids))
    stats, dis = compare(A, Bp, ids)
    (B / "agreement.json").write_text(json.dumps(stats, indent=2) + "\n")
    (B / "disagreements.jsonl").write_text("".join(
        json.dumps({"id": i, "pass_a": A[i], "pass_b": Bp[i]}, ensure_ascii=False) + "\n" for i in dis))
    agreed = {i: dict(A[i], decided_by="both_passes") for i in ids if i not in dis}
    (B / "labels.jsonl").write_text("".join(json.dumps(agreed[i], ensure_ascii=False) + "\n" for i in ids if i in agreed))
    print(json.dumps(stats, indent=2))


def merge(adj: str) -> None:
    """Add the adjudicator's decisions to benchmark/labels.jsonl (one line per claim)."""
    claims = [json.loads(x) for x in (B / "claims.jsonl").read_text().splitlines() if x.strip()]
    have = read(B / "labels.jsonl")
    for i, r in read(adj).items():
        have[i] = dict(r, decided_by="adjudicator")
    missing = [c["id"] for c in claims if c["id"] not in have]
    if missing:
        sys.exit(f"Still missing: {missing}")
    (B / "labels.jsonl").write_text("".join(json.dumps(have[c["id"]], ensure_ascii=False) + "\n" for c in claims))
    print(f"labels.jsonl complete: {len(claims)} claims, {sum(v.get('decided_by') == 'adjudicator' for v in have.values())} adjudicated")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--merge":
        merge(sys.argv[2])
    elif len(sys.argv) == 3:
        main(sys.argv[1], sys.argv[2])
    else:
        sys.exit(__doc__)
