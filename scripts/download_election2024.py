"""Second out-of-sample check (pre-registration deviation D1): the 2024 US election.

Downloads resolved Polymarket *politics* markets that stopped trading between
2024-10-01 and 2024-12-15 (presidential, state-level, Senate, House, ...) into
data/election2024/polymarket/ (git-ignored). The Phase 0 grade is then
applied **frozen** (no refitting) by scripts/run_election2024.py, so this is a
genuine test on a different election cycle two years earlier.

    python scripts/download_election2024.py
"""
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars.data import polymarket as pm   # noqa: E402

START, END = "2024-10-01T00:00:00Z", "2024-12-15T00:00:00Z"
OUT = Path("data/election2024/polymarket")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    mf = OUT / "markets.csv"
    if mf.exists():
        sample = pd.read_csv(mf)
    else:
        sample = pm.sample_markets(START, END, per_band={"politics": 150}, groups=("politics",), seed=2024)
        sample.to_csv(mf, index=False)
    print(f"{len(sample)} markets", flush=True)
    t0 = time.time()
    for i, row in enumerate(sample.to_dict("records")):
        try:
            n, complete = pm.download_market(OUT, row)
        except Exception as e:      # keep going overnight
            print(f"  skip {row['ticker']}: {e}", flush=True)
            continue
        if i % 25 == 0:
            print(f"[{i}/{len(sample)}] trades={n} complete={complete} elapsed={time.time()-t0:.0f}s", flush=True)
    print("ELECTION2024_DONE", flush=True)


if __name__ == "__main__":
    main()
