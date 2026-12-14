"""Download the Kalshi Phase 0 sample (resumable). Writes to data/kalshi/ (git-ignored).

    python scripts/download_kalshi.py            # full run (~30-60 min)
    python scripts/download_kalshi.py --quick    # 2 categories, for testing

    # 2025 extension (deviation D7): different window, politics + macro only,
    # its own folder and seed so the original sample is untouched.
    python scripts/download_kalshi.py --start 2025-01-01 --end 2026-04-01 \
        --seed 2025 --focus-only --out data/ext2025/kalshi
"""
import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars.data import kalshi_history as kh          # noqa: E402
from bars.data.kalshi import RestClient             # noqa: E402

START, END = "2026-04-01", "2026-12-10"   # pre-registered window (the defaults below)


def ts(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/kalshi")
    ap.add_argument("--quick", action="store_true")
    # Window and seed. Defaults = the original pre-registered Phase 0 run.
    ap.add_argument("--start", default=START, help="first close date (YYYY-MM-DD, UTC)")
    ap.add_argument("--end", default=END, help="last close date (YYYY-MM-DD, UTC)")
    ap.add_argument("--seed", type=int, default=7, help="random seed for which markets are sampled")
    ap.add_argument("--focus-only", action="store_true",
                    help="only Politics, Elections, Economics, Financials (the focus set)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    client = RestClient()
    mf = out / "markets.csv"
    if mf.exists():
        sample = pd.read_csv(mf)
        print(f"reusing sample: {len(sample)} markets")
    else:
        if a.quick:
            kh.CATEGORIES = ("Economics", "Crypto")
        elif a.focus_only:
            kh.CATEGORIES = tuple(c for c in kh.CATEGORIES if c in kh.FOCUS)
        sample = kh.sample_markets(client, ts(a.start), ts(a.end), seed=a.seed,
                                   series_per_category=2 if a.quick else 10,
                                   markets_per_series=5 if a.quick else 25)
        sample.to_csv(mf, index=False)
        print(f"sampled {len(sample)} markets")
    cut = kh.cutoffs(client)
    t0 = time.time()
    for i, row in enumerate(sample.to_dict("records")):
        try:
            n, c = kh.download_market(client, out, row, cut)
        except Exception as e:  # one bad market should not stop an overnight download
            print(f"  skip {row['ticker']}: {e}", flush=True)
            continue
        if i % 50 == 0:
            print(f"[{i}/{len(sample)}] {row['ticker']} trades={n} candles={c} "
                  f"elapsed={time.time()-t0:.0f}s requests={client.stats}", flush=True)
    kh.write_manifest(out, {"window": [a.start, a.end], "seed": a.seed, "n_markets": len(sample), "finished": time.time(),
                            "cutoffs": cut, "client_stats": client.stats})
    print("done", client.stats)


if __name__ == "__main__":
    main()
