"""Scheduled close for every sampled Kalshi market (deviation D6).

The Phase 0 snapshot must be fixed *before* the outcome is known. A market's
``close_time`` moves earlier when it "closes early" because the event
happened, so anchoring the snapshot to it selects on the outcome. Kalshi
publishes the schedule separately: ``can_close_early`` and
``expected_expiration_time``. This script saves them to
data/kalshi/schedule.csv (git-ignored). Resumable.
"""
import argparse
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars.data.kalshi import RestClient   # noqa: E402

FIELDS = ("ticker", "close_time", "expected_expiration_time", "latest_expiration_time", "can_close_early")


def main():
    # --dir picks the sample folder: data/kalshi (default, original Phase 0) or
    # data/ext2025/kalshi (2025 extension, deviation D7).
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/kalshi")
    d = Path(ap.parse_args().dir)
    OUT = d / "schedule.csv"
    c = RestClient()
    tickers = pd.concat([pd.read_csv(f) for f in (d / "markets.csv", d / "markets_extra.csv")
                         if f.exists()]).ticker.unique()
    done = set(pd.read_csv(OUT).ticker) if OUT.exists() else set()
    rows, t0 = [], time.time()
    for i, t in enumerate(tickers):
        if t in done:
            continue
        m = None
        for path in (f"/markets/{t}", f"/historical/markets/{t}"):
            try:
                d = c.get(path)
            except Exception:
                d = None
            if d and d.get("market"):
                m = d["market"]
                break
        rows.append({k: (m or {}).get(k) for k in FIELDS} | {"ticker": t, "found": m is not None})
        if len(rows) >= 200 or i == len(tickers) - 1:
            pd.DataFrame(rows).to_csv(OUT, mode="a", header=not OUT.exists(), index=False)
            rows = []
            print(f"[{i + 1}/{len(tickers)}] {time.time() - t0:.0f}s", flush=True)
    if rows:
        pd.DataFrame(rows).to_csv(OUT, mode="a", header=not OUT.exists(), index=False)
    print("SCHEDULE_DONE", flush=True)


if __name__ == "__main__":
    main()
