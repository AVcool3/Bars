"""Scheduled end (endDate) and actual stop (closedTime) for every sampled
Polymarket market, for the 2026 sample and the 2024 election sample (deviation D6).

Saves <dir>/schedule.csv next to each markets.csv (git-ignored). Resumable.
"""
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars.data import polymarket as pm   # noqa: E402


def run(d: Path):
    out = d / "schedule.csv"
    ids = pd.read_csv(d / "markets.csv").ticker.unique().tolist()
    done = set(pd.read_csv(out).ticker) if out.exists() else set()
    todo = [i for i in ids if i not in done]
    t0 = time.time()
    for k in range(0, len(todo), 20):
        batch = todo[k:k + 20]
        rows = []
        for cid in batch:   # one id per call: Gamma's list filters are unreliable for many ids
            m = (pm.get_json(f"{pm.GAMMA}/markets", {"condition_ids": cid, "closed": "true"}) or [{}])
            m = m[0] if m else {}
            rows.append({"ticker": cid, "end_date": pm.parse_time(m.get("endDate")),
                         "closed_time": pm.parse_time(m.get("closedTime")), "found": bool(m)})
        pd.DataFrame(rows).to_csv(out, mode="a", header=not out.exists(), index=False)
        print(f"{d}: {k + len(batch)}/{len(todo)} {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    # With folder arguments, only those (e.g. data/ext2025/polymarket for the
    # 2025 extension); without, the original two samples.
    dirs = [Path(x) for x in sys.argv[1:]] or [Path("data/polymarket"), Path("data/election2024/polymarket")]
    for d in dirs:
        run(d)
    print("PM_SCHEDULE_DONE", flush=True)
