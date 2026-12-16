"""Write frontend/public/data/benchmark.json: the claim-benchmark numbers the Verify
page shows. Reads only the committed results (reports/benchmark_*.json,
benchmark/agreement.json, benchmark/labels.jsonl), so it never re-runs anything.

    python scripts/bench_site.py
"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    test = json.loads((ROOT / "reports/benchmark_test.json").read_text())
    dev = json.loads((ROOT / "reports/benchmark_dev.json").read_text())
    agree = json.loads((ROOT / "benchmark/agreement.json").read_text())
    labels = [json.loads(x) for x in (ROOT / "benchmark/labels.jsonl").read_text().splitlines() if x.strip()]
    counts = Counter(l["primary_label"] for l in labels)

    def pick(d):
        return {k: d[k] for k in ("n", "identifiable", "errors", "correct", "error_rate", "recall",
                                  "false_alarm_rate", "cannot_verify_rate", "ci95")} | {
            "flagged_errors": sum(v["flagged"] for k, v in d["by_label"].items() if k not in ("correct", "unidentifiable")),
            "flagged_correct": d["by_label"]["correct"]["flagged"],
            "injected": d.get("injected_supplementary")}

    out = {
        "generated_from": "reports/benchmark_test.json, reports/benchmark_dev.json, benchmark/",
        "report": "reports/BENCHMARK.md",
        "sentences": len(labels), "articles": len({json.loads(x)["url"] for x in (ROOT / "benchmark/claims.jsonl").read_text().splitlines() if x.strip()}),
        "labels": dict(counts),
        "agreement": {"label": agree["primary_label_agreement"], "kappa": agree["primary_label_kappa"],
                      "market": agree["market_agreement_when_both_identified"]},
        "test": pick(test), "dev": pick(dev),
        "bar": test["bar"],
    }
    p = ROOT / "frontend/public/data/benchmark.json"
    p.write_text(json.dumps(out, indent=2) + "\n")
    print(p)


if __name__ == "__main__":
    main()
