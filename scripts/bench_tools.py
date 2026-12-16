"""Command-line tools for labelling the claim benchmark (see docs/BENCHMARK_PROTOCOL.md).

Find the market a sentence refers to, then look up its price at publication:

  .venv/bin/python scripts/bench_tools.py poly-search "Mamdani mayor"
  .venv/bin/python scripts/bench_tools.py kalshi-search "fed decision"
  .venv/bin/python scripts/bench_tools.py kalshi-markets KXFEDDECISION
  .venv/bin/python scripts/bench_tools.py kalshi-markets KXFEDDECISION KXFEDDECISION-25DEC
  .venv/bin/python scripts/bench_tools.py price polymarket 0xebdd... 2025-10-01
  .venv/bin/python scripts/bench_tools.py price kalshi KXFEDDECISION-25DEC-C25 2025-11-20T14:05:00-05:00
  .venv/bin/python scripts/bench_tools.py prior kalshi KXFEDDECISION-25DEC-C25 2025-11-20T14:05:00-05:00 72
``prior`` gives the price range over the N hours (default 72) before a time,
with the last price in each hour (for the `stale` label).

``price`` takes a date (then the whole US-Eastern day is summarised) or a full
ISO time. Output is JSON (see bars/history.py for the fields).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bars import history as H  # noqa: E402


def main(argv):
    cmd, args = argv[0], argv[1:]
    if cmd == "poly-search":
        out = H.search_polymarket(" ".join(args))
    elif cmd == "kalshi-search":
        out = H.search_kalshi(" ".join(args))
    elif cmd == "kalshi-markets":
        # kalshi-markets SERIES [EVENT_TICKER]: all markets of a series, or of one event
        out = H.kalshi_events(args[0], event=args[1] if len(args) > 1 else None)
    elif cmd == "price":
        venue, mid, when = args[0], args[1], args[2]
        t, date_only = H.parse_when(when)
        out = H.snapshot(venue, mid, t)
        if out is not None:
            out["date_only"] = date_only
            out["t"] = t
    elif cmd == "prior":
        venue, mid, when = args[0], args[1], args[2]
        hours = float(args[3]) if len(args) > 3 else 72
        t, _ = H.parse_when(when)
        out = H.prior_range(venue, mid, t, hours)
    else:
        sys.exit(__doc__)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main(sys.argv[1:])
