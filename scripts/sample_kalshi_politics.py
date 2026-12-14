"""Supplementary Kalshi sample: many more Politics/Elections series.

The main sampler looks at the biggest series by lifetime volume, but most big
Kalshi politics series are long-dated (e.g. 2028) and had not settled by
2026-12-10, while the 2026 midterm races are spread over hundreds of smaller
series. This script scans up to 600 Politics + Elections series, keeps every
series with >= 3 usable settled markets, and draws up to 30 markets from each
(seeded). Output: data/kalshi/markets_extra.csv, then downloads trades and
candles into the same folders as the main sample (resumable).
"""
import random
import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars.data import kalshi_history as kh   # noqa: E402
from bars.data.kalshi import RestClient      # noqa: E402

START, END = "2026-04-01", "2026-12-10"


def ts(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


def main():
    # Defaults = the original Phase 0 run. The 2025 extension (deviation D7) uses
    #   --start 2025-01-01 --end 2026-04-01 --seed 2025 --out data/ext2025/kalshi
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/kalshi")
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=END)
    ap.add_argument("--seed", type=int, default=11)
    a = ap.parse_args()
    out = Path(a.out)
    client = RestClient()
    mf = out / "markets_extra.csv"
    main_sample = set(pd.read_csv(out / "markets.csv").ticker)
    if mf.exists():
        sample = pd.read_csv(mf)
    else:
        rng = random.Random(a.seed)
        st = kh.series_table(client)
        st = st[st.category.isin(["Politics", "Elections"])].head(600)
        rows = []
        for i, s in enumerate(st.itertuples()):
            mk = [m for m in kh.settled_markets(client, s.series, ts(a.start), ts(a.end))
                  if kh.usable(m, ts(a.start), ts(a.end)) and m["ticker"] not in main_sample]
            if len(mk) < 3:
                continue
            rng.shuffle(mk)
            for m in mk[:30]:
                rows.append({"venue": "kalshi", "category": "politics", "kalshi_category": s.category,
                             "series": s.series, "ticker": m["ticker"], "event": m.get("event_ticker"),
                             "title": m.get("title"), "open_time": m.get("open_time"),
                             "close_time": m.get("close_time"), "result": m.get("result"),
                             "volume": kh.num(m.get("volume_fp"))})
            if i % 25 == 0:
                print(f"scanned {i} series, {len(rows)} markets so far", flush=True)
        sample = pd.DataFrame(rows)
        sample.to_csv(mf, index=False)
        print(f"sampled {len(sample)} extra politics markets from {sample.series.nunique()} series")
    cut = kh.cutoffs(client)
    t0 = time.time()
    for i, row in enumerate(sample.to_dict("records")):
        try:
            n, c = kh.download_market(client, out, row, cut)
        except Exception as e:  # one bad market should not stop an overnight download
            print(f"  skip {row['ticker']}: {e}", flush=True)
            continue
        if i % 50 == 0:
            print(f"[{i}/{len(sample)}] trades={n} candles={c} elapsed={time.time()-t0:.0f}s", flush=True)
    print("done", client.stats)


if __name__ == "__main__":
    main()
