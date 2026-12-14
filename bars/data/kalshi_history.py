"""Download settled Kalshi markets for the Phase 0 backtest.

What this does, in order:

1. ``series_table``: every Kalshi series with its category and lifetime volume
   (multivariate "combo" series, ``KXMVE*``, are dropped: they are parlays).
2. ``sample_markets``: per category, a *spread* of series (not just the biggest
   ones, so thin markets are represented), then a **seeded random** sample of
   settled yes/no markets in each series. This follows the pre-registration
   (docs/PREREGISTRATION.md, "Sampling").
3. ``download_market``: for one market, every public trade in the 8 days
   before close and the hourly candles (YES bid/ask) for the same span. These
   are saved to ``data/kalshi/trades/<ticker>.csv.gz`` and
   ``data/kalshi/candles/<ticker>.csv.gz``. Re-running skips files that exist,
   so an interrupted download resumes where it stopped.

Kalshi splits its data at a moving "historical cutoff" (2026-10-14 when this
was written): older markets and trades come from ``/historical/*`` endpoints,
newer ones from the live endpoints. ``fetch_trades`` and ``fetch_candles``
route each request to the right one.

Data policy: everything written here is git-ignored (see docs/DATA_POLICY.md).
"""

from __future__ import annotations

import json
import urllib.error
import random
from pathlib import Path

import pandas as pd

from .kalshi import RestClient, iso_to_ms, num

# Categories as Kalshi names them on /series.
CATEGORIES = (
    "Economics", "Financials", "Crypto", "Climate and Weather", "Politics", "Elections",
    "Sports", "Mentions", "Entertainment", "Companies", "Commodities", "Science and Technology",
)

# Priority (user, 2026-12-14): politics/elections first, macro second. These
# get many more series and markets; the rest form a smaller comparison group.
FOCUS = {"Politics": "politics", "Elections": "politics", "Economics": "macro", "Financials": "macro"}
BUDGET = {"focus": (20, 30), "other": (3, 10)}     # (series per category, markets per series)

LOOKBACK_DAYS = 8          # 7-day feature window + 1 day from snapshot to close
CANDLE_MAX_PERIODS = 5000  # Kalshi's per-request limit on candles


def _ts(iso: str) -> int:
    """ISO timestamp -> unix seconds."""
    return iso_to_ms(iso) // 1000


def cutoffs(client: RestClient) -> dict:
    """Live/historical boundaries as unix seconds (e.g. trades_created_ts)."""
    c = client.get("/historical/cutoff") or {}
    return {k: _ts(v) for k, v in c.items() if isinstance(v, str)}


def series_table(client: RestClient) -> pd.DataFrame:
    """All non-combo series, biggest first."""
    d = client.get("/series", {"include_volume": "true", "limit": 1000}) or {}
    rows = [{"series": s["ticker"], "category": s.get("category"), "title": s.get("title"),
             "volume": num(s.get("volume_fp"))} for s in d.get("series", [])]
    df = pd.DataFrame(rows)
    return df[~df.series.str.startswith("KXMVE")].sort_values("volume", ascending=False)


def settled_markets(client: RestClient, series: str, start: int, end: int, max_pages: int = 10) -> list[dict]:
    """Markets of ``series`` that closed in [start, end], from live AND historical endpoints."""
    out = {}
    for path, params in (("/markets", {"series_ticker": series, "status": "settled",
                                       "min_close_ts": start, "max_close_ts": end}),
                         ("/historical/markets", {"series_ticker": series,
                                                  "min_close_ts": start, "max_close_ts": end})):
        cursor = None
        for _ in range(max_pages):
            d = client.get(path, {**params, "limit": 1000, "cursor": cursor})
            if not d:
                break
            for m in d.get("markets", []):
                out[m["ticker"]] = m
            cursor = d.get("cursor")
            if not cursor:
                break
    return list(out.values())


def usable(m: dict, start: int, end: int, min_contracts: float = 50, min_life_h: float = 30) -> bool:
    """Keep a market if it settled yes/no inside the window, traded at least
    ``min_contracts`` and was open long enough to have a snapshot 24 h before
    close plus some history before that. (/historical/markets ignores the
    close-time filters, so the window is checked again here.)"""
    try:
        close = _ts(m["close_time"])
        opened = _ts(m["open_time"]) if m.get("open_time") else close
    except (KeyError, ValueError, TypeError):
        return False
    return (m.get("result") in ("yes", "no") and start <= close <= end
            and num(m.get("volume_fp")) >= min_contracts and close - opened >= min_life_h * 3600)


def sample_markets(client: RestClient, start: int, end: int, seed: int = 7,
                   series_per_category: int = 10, series_tried: int = 60, markets_per_series: int = 25,
                   log=print) -> pd.DataFrame:
    """Seeded random sample, spread across categories and series sizes.

    Per category we look at up to ``series_tried`` series and keep every
    *other* one that has enough settled markets (rank 1, 3, 5, ...), so the
    sample reaches beyond the very biggest series. Within a series we draw
    ``markets_per_series`` markets at random.
    """
    rng = random.Random(seed)
    st = series_table(client)
    rows = []
    for cat in CATEGORIES:
        n_series, n_markets = BUDGET["focus" if cat in FOCUS else "other"]
        # Local names: the first version overwrote series_per_category here, so every
        # category after the first "other" one was capped at 3 series (review finding 7).
        series_cat = min(series_per_category, n_series) if series_per_category < 10 else n_series
        markets_per_series_cat = min(markets_per_series, n_markets) if markets_per_series < 25 else n_markets
        kept, seen = 0, 0
        for _, s in st[st.category == cat].head(series_tried).iterrows():
            mk = [m for m in settled_markets(client, s.series, start, end) if usable(m, start, end)]
            if len(mk) < 3:
                continue
            seen += 1
            if seen % 2 == 0:          # skip every other series to spread across sizes
                continue
            rng.shuffle(mk)
            for m in mk[:markets_per_series_cat]:
                rows.append({"venue": "kalshi", "category": FOCUS.get(cat, "other"),
                             "kalshi_category": cat, "series": s.series,
                             "ticker": m["ticker"], "event": m.get("event_ticker"),
                             "title": m.get("title"), "open_time": m.get("open_time"),
                             "close_time": m.get("close_time"), "result": m.get("result"),
                             "volume": num(m.get("volume_fp"))})
            kept += 1
            log(f"  {cat:24s} {s.series:30s} {len(mk):5d} usable markets")
            if kept >= series_cat:
                break
    return pd.DataFrame(rows)


def fetch_trades(client: RestClient, ticker: str, start: int, end: int, trades_cutoff: int,
                 max_pages: int = 200) -> pd.DataFrame:
    """All public trades for ``ticker`` in [start, end] (unix s), YES-terms prices."""
    rows = {}
    spans = []
    if start < trades_cutoff:
        spans.append(("/historical/trades", start, min(end, trades_cutoff)))
    if end >= trades_cutoff:
        spans.append(("/markets/trades", max(start, trades_cutoff), end))
    for path, a, b in spans:
        cursor = None
        for _ in range(max_pages):
            d = client.get(path, {"ticker": ticker, "min_ts": a, "max_ts": b, "limit": 1000, "cursor": cursor})
            if not d:
                break
            for t in d.get("trades", []):
                rows[t["trade_id"]] = t
            cursor = d.get("cursor")
            if not cursor:
                break
    cols = ["ts", "price", "size", "side"]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame([{
        "ts": iso_to_ms(t["created_time"]) / 1000.0,
        "price": num(t.get("yes_price_dollars")),
        "size": num(t.get("count_fp")),
        # +1 = taker bought YES, -1 = taker sold YES
        "side": 1 if (t.get("taker_book_side") or ("bid" if t.get("taker_side") == "yes" else "ask")) == "bid" else -1,
    } for t in rows.values()])
    return df.sort_values("ts").reset_index(drop=True)[cols]


def fetch_candles(client: RestClient, series: str, ticker: str, start: int, end: int,
                  settled_cutoff: int, close_ts: int) -> pd.DataFrame:
    """Hourly candles: YES bid/ask at the end of each hour, plus volume."""
    hist = close_ts < settled_cutoff
    live_path = f"/series/{series}/markets/{ticker}/candlesticks"
    hist_path = f"/historical/markets/{ticker}/candlesticks"
    params = {"start_ts": start, "end_ts": end, "period_interval": 60}
    # A market that closed near the historical cutoff can live in either store,
    # so on a 404 we try the other one. If neither has it, we return no candles:
    # the quoted-spread feature is then missing and filled with the training median.
    d = None
    for path in ((hist_path, live_path) if hist else (live_path, hist_path)):
        try:
            d = client.get(path, params)
            break
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    rows = []
    for c in (d or {}).get("candlesticks", []):
        yb, ya = c.get("yes_bid") or {}, c.get("yes_ask") or {}
        # Live candles use "close_dollars"/"volume_fp"; historical ones use "close"/"volume".
        rows.append({"ts": int(c["end_period_ts"]),
                     "bid": num(yb.get("close_dollars", yb.get("close"))),
                     "ask": num(ya.get("close_dollars", ya.get("close"))),
                     "volume": num(c.get("volume_fp", c.get("volume")))})
    cols = ["ts", "bid", "ask", "volume"]
    return (pd.DataFrame(rows).drop_duplicates("ts").sort_values("ts").reset_index(drop=True)[cols]
            if rows else pd.DataFrame(columns=cols))


def download_market(client: RestClient, out: Path, row: dict, cut: dict) -> tuple[int, int]:
    """Trades + candles for one market (resumable). Returns (n_trades, n_candles)."""
    out = Path(out)
    tf = out / "trades" / f"{row['ticker']}.csv.gz"
    cf = out / "candles" / f"{row['ticker']}.csv.gz"
    if tf.exists() and cf.exists():
        return -1, -1
    tf.parent.mkdir(parents=True, exist_ok=True)
    cf.parent.mkdir(parents=True, exist_ok=True)
    close = _ts(row["close_time"])
    start = close - LOOKBACK_DAYS * 86400
    tr = fetch_trades(client, row["ticker"], start, close, cut["trades_created_ts"])
    cd = fetch_candles(client, row["series"], row["ticker"], start, close, cut["market_settled_ts"], close)
    tr.to_csv(tf, index=False)
    cd.to_csv(cf, index=False)
    return len(tr), len(cd)


def write_manifest(out: Path, info: dict) -> None:
    (Path(out) / "manifest.json").write_text(json.dumps(info, indent=2, default=str))
