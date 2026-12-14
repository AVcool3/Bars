"""Polymarket public data: closed markets, trades with wallets, live books.

Endpoints (checked 2026-12-14):

* Gamma ``/markets?closed=true&end_date_min=..&end_date_max=..`` lists markets.
  ``outcomePrices`` is a JSON string such as '["1", "0"]' (Yes won) and
  ``closedTime`` is when the market closed. ``clobTokenIds`` gives the token
  ids of the Yes and No shares.
* Data API v2 ``/v2/trades?condition=<conditionId>&limit=1000&cursor=..``
  returns fills **newest first**, one row per fill, with the **taker's**
  wallet only (``proxy_wallet``). Time filters are ignored, so we page
  backwards and stop once we are past the window we need.
  ``price`` is the price of the outcome that traded; ``outcome_index`` 0 is
  "Yes", so a fill on "No" at 0.30 is a YES price of 0.70.
* CLOB ``/book?token_id=..`` returns the live order book (used by the recorder).

Everything here uses only the standard library plus pandas, so it runs in the
same environment as the rest of the package.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import pandas as pd

GAMMA = "https://gamma-api.polymarket.com"
DATA = "https://data-api.polymarket.com"
CLOB = "https://clob.polymarket.com"

# Volume bands for stratified sampling (pre-registration: "Sampling").
VOLUME_BANDS = ((1_000, 10_000), (10_000, 100_000), (100_000, 1_000_000), (1_000_000, 1e12))


def get_json(url: str, params: dict | None = None, retries: int = 6, timeout: float = 25.0):
    """GET with exponential backoff on 429/5xx and network errors. None if it gives up."""
    q = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
    full = url + (f"?{q}" if q else "")
    delay = 1.0
    for attempt in range(retries + 1):
        req = urllib.request.Request(full, headers={"User-Agent": "bars-research/0.1",
                                                    "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == retries:
                return None
        except (urllib.error.URLError, OSError):
            if attempt == retries:
                return None
        time.sleep(delay)
        delay = min(delay * 2, 30.0)
    return None


def parse_time(s: str | None) -> float | None:
    """Gamma uses both '2026-11-04T04:59:00Z' and '2026-11-04 09:42:00.14+00'."""
    if not s:
        return None
    s = s.strip().replace(" ", "T")
    if s.endswith("+00"):
        s += ":00"
    s = s.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def resolved_outcome(m: dict) -> int | None:
    """1 if Yes won, 0 if No won, None if not a clean binary resolution."""
    try:
        outcomes = json.loads(m.get("outcomes") or "[]")
        prices = json.loads(m.get("outcomePrices") or "[]")
    except (TypeError, ValueError):
        return None
    if [o.lower() for o in outcomes] != ["yes", "no"] or len(prices) != 2:
        return None
    if prices == ["1", "0"]:
        return 1
    if prices == ["0", "1"]:
        return 0
    return None


def effective_close(m: dict) -> float | None:
    """When trading stopped: the earlier of closedTime and endDate.

    A market can close early (closedTime < endDate) when the answer becomes
    known; when closedTime is later than endDate it is usually the resolution
    time, and trading had already stopped at endDate.
    """
    times = [t for t in (parse_time(m.get("closedTime")), parse_time(m.get("endDate"))) if t]
    return min(times) if times else None


# Topic groups, by Polymarket tag id (looked up via /tags/slug/<slug> on 2026-12-14).
# Priority (user, 2026-12-14): politics/elections first, macro second; "other"
# is a smaller comparison group drawn without a tag filter.
TAG_GROUPS = {
    "politics": (2, 144, 102289),                  # politics, elections, midterms
    "macro": (100328, 159, 702, 100201, 370),      # economy, fed, inflation, recession, gdp
    "other": (None,),
}
PER_BAND = {"politics": 400, "macro": 400, "other": 120}


def list_closed_markets(start_iso: str, end_iso: str, vmin: float, vmax: float, tag_id: int | None = None,
                        page: int = 100, max_pages: int = 15) -> list[dict]:
    """Closed markets whose endDate is in the window and volume is in [vmin, vmax).

    Gamma serves at most 100 rows per request, so we page in 100s (up to
    ``max_pages``). ``tag_id`` restricts to one topic tag.
    """
    out = []
    for i in range(max_pages):
        d = get_json(f"{GAMMA}/markets", {"closed": "true", "end_date_min": start_iso, "end_date_max": end_iso,
                                          "volume_num_min": vmin, "volume_num_max": vmax, "tag_id": tag_id,
                                          "limit": page, "offset": i * page})
        if not d:
            break
        out += d
        if len(d) < page:
            break
    return out


def _row(m: dict, group: str, start: float, end: float, min_life_h: float) -> dict | None:
    """One sample row, or None if the market is not a clean, usable binary market."""
    y = resolved_outcome(m)
    close = effective_close(m)
    opened = parse_time(m.get("startDate")) or parse_time(m.get("createdAt"))
    if y is None or close is None or opened is None or close - opened < min_life_h * 3600:
        return None
    # The window applies to when trading stopped, not to endDate: markets that
    # closed early (before the window) are dropped here.
    if not (start <= close <= end):
        return None
    ev = (m.get("events") or [{}])[0]
    return {"venue": "polymarket", "category": group, "series": ev.get("slug"),
            "ticker": m["conditionId"], "event": str(ev.get("id") or m["conditionId"]),
            "title": m.get("question"), "open_time": opened, "close_time": close,
            "result": "yes" if y == 1 else "no", "volume": float(m.get("volumeNum") or 0),
            "neg_risk": bool(m.get("negRisk"))}


def sample_markets(start_iso: str, end_iso: str, per_band: dict | None = None, seed: int = 7,
                   min_life_h: float = 48, log=print, groups: tuple | None = None) -> pd.DataFrame:
    """Seeded random sample of clean binary markets, per topic group and volume band.

    A market tagged both politics and macro is kept once, in the first group.
    """
    per_band = per_band or PER_BAND
    rng = random.Random(seed)
    start, end = parse_time(start_iso), parse_time(end_iso)
    seen, rows = set(), []
    for group, tags in TAG_GROUPS.items():
        if groups and group not in groups:       # e.g. groups=("politics",) for the 2024 check
            continue
        for vmin, vmax in VOLUME_BANDS:
            pool = {}
            for tag in tags:
                for m in list_closed_markets(start_iso, end_iso, vmin, vmax, tag_id=tag):
                    r = _row(m, group, start, end, min_life_h)
                    if r and r["ticker"] not in seen:
                        pool[r["ticker"]] = r
            good = sorted(pool.values(), key=lambda r: r["ticker"])   # stable order before shuffling
            rng.shuffle(good)
            kept = good[:per_band[group]]
            seen.update(r["ticker"] for r in kept)
            rows += kept
            log(f"  {group:9s} ${vmin:>12,.0f}-{vmax:<16,.0f} usable={len(good):5d} kept={len(kept)}")
    return pd.DataFrame(rows)


def fetch_trades(condition_id: str, since_ts: float, max_pages: int = 150) -> pd.DataFrame:
    """Fills for one market back to ``since_ts`` (unix s), YES-terms prices.

    Columns: ts, price (YES), size (shares), side (+1 taker bought YES,
    -1 taker sold YES), wallet, usd (dollars traded).
    """
    rows, cursor, failed = [], None, False
    for page in range(max_pages):
        d = get_json(f"{DATA}/v2/trades", {"condition": condition_id, "limit": 1000, "cursor": cursor})
        if not d or "data" not in d:
            # A failed request is not "no trades": mark the market incomplete so
            # the analysis skips it instead of treating it as a dead market.
            failed = d is None
            break
        batch = d["data"]
        for t in batch:
            yes = t.get("outcome_index") == 0
            px = float(t["price"])
            buy = t.get("side") == "BUY"
            rows.append({"ts": float(t["timestamp"]),
                         "price": px if yes else 1.0 - px,
                         "size": float(t["size"]),
                         # buying No = selling Yes exposure
                         "side": (1 if buy else -1) * (1 if yes else -1),
                         "wallet": t.get("proxy_wallet"),
                         "usd": px * float(t["size"])})
        oldest = min((float(t["timestamp"]) for t in batch), default=since_ts)
        cursor = (d.get("pagination") or {}).get("next_cursor")
        if not cursor or oldest < since_ts:
            break
    cols = ["ts", "price", "size", "side", "wallet", "usd"]
    if not rows:
        df = pd.DataFrame(columns=cols)
        df.attrs["complete"] = not failed
        return df
    df = pd.DataFrame(rows)
    # complete = we reached back past since_ts (or ran out of history), not the page cap
    df.attrs["complete"] = bool(df.ts.min() < since_ts or not cursor)
    out = df[df.ts >= since_ts].sort_values("ts").reset_index(drop=True)[cols]
    out.attrs["complete"] = df.attrs["complete"]
    return out


def download_market(out: Path, row: dict, lookback_days: float = 8) -> tuple[int, bool]:
    """Save trades for one market to data/polymarket/trades/<condition>.csv.gz (resumable).

    Returns (n_trades, complete). ``complete`` is False when the page cap was
    hit before reaching the start of the window (only very busy markets);
    those are recorded in ``incomplete.txt`` and dropped from Phase 0.
    """
    f = Path(out) / "trades" / f"{row['ticker']}.csv.gz"
    if f.exists():
        return -1, True
    f.parent.mkdir(parents=True, exist_ok=True)
    df = fetch_trades(row["ticker"], row["close_time"] - lookback_days * 86400)
    complete = df.attrs.get("complete", True)
    if not complete:
        with open(Path(out) / "incomplete.txt", "a") as fh:
            fh.write(row["ticker"] + "\n")
    df.to_csv(f, index=False)
    return len(df), complete


def book(token_id: str) -> dict | None:
    """Live CLOB order book for one outcome token."""
    return get_json(f"{CLOB}/book", {"token_id": token_id})
