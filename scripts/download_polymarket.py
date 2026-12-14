"""Download the Polymarket Phase 0 sample (resumable). Writes to data/polymarket/ (git-ignored).

    python scripts/download_polymarket.py
    python scripts/download_polymarket.py --quick
"""
import argparse
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars.data import polymarket as pm   # noqa: E402

START, END = "2026-04-01T00:00:00Z", "2026-12-10T00:00:00Z"   # pre-registered window


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/polymarket")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    mf = out / "markets.csv"
    if mf.exists():
        sample = pd.read_csv(mf)
        print(f"reusing sample: {len(sample)} markets")
    else:
        sample = pm.sample_markets(START, END, per_band={"politics": 5, "macro": 5, "other": 3} if a.quick else None)
        sample.to_csv(mf, index=False)
        print(f"sampled {len(sample)} markets")
    t0 = time.time()
    for i, row in enumerate(sample.to_dict("records")):
        n, complete = pm.download_market(out, row)
        if i % 50 == 0:
            print(f"[{i}/{len(sample)}] trades={n} complete={complete} elapsed={time.time()-t0:.0f}s", flush=True)
    print("done")


if __name__ == "__main__":
    main()
