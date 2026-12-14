# Copied from AVcool3/Market-MakingTests-Hone hone_mm/data/kalshi.py (same author), unchanged except this line.
"""Kalshi market data: parsing, order books, REST client and request signing.

Everything here follows Kalshi's documentation as checked on 2026-11-13
(docs.kalshi.com; see docs/DATA_SOURCES.md):

* Prices and sizes are fixed-point *strings*: ``"0.4200"`` dollars,
  ``"13.00"`` contracts (fractional contracts and sub-penny prices exist).
* The book lists only BIDS: YES bids and NO bids. A NO bid at price p is the
  same as a YES ask at 1 - p, so in YES terms
      best ask = 1 - best NO bid,   mid = (best YES bid + best ask) / 2.
* Trade direction: ``taker_book_side`` "bid" = the taker bought YES (lifted a
  YES ask; a maker SOLD YES), "ask" = the taker sold YES (hit a YES bid; a
  maker BOUGHT YES). The older ``taker_side`` field is deprecated.
* Public REST endpoints need no account. The WebSocket needs an API key even
  for public channels: sign  timestamp_ms + "GET" + path  with RSA-PSS/SHA-256
  (or Ed25519) and send KALSHI-ACCESS-KEY / -SIGNATURE / -TIMESTAMP headers.

All prices in this package are in YES terms and in dollars (0..1).
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime

REST_BASE = "https://external-api.kalshi.com/trade-api/v2"
REST_BASE_DEMO = "https://external-api.demo.kalshi.co/trade-api/v2"
WS_URL = "wss://external-api-ws.kalshi.com/trade-api/ws/v2"
WS_URL_DEMO = "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2"
WS_PATH = "/trade-api/ws/v2"


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------
def num(x) -> float:
    """Kalshi fixed-point string (or number) -> float. None/'' -> nan."""
    if x is None or x == "":
        return float("nan")
    return float(x)


def iso_to_ms(s: str) -> int:
    """'2026-11-13T17:23:33.295161Z' -> unix milliseconds."""
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


def maker_side(taker_book_side: str) -> int:
    """+1 if the passive (maker) side BOUGHT YES, -1 if it SOLD YES.

    taker_book_side "ask" = taker sold YES into a YES bid -> maker bought (+1).
    taker_book_side "bid" = taker bought YES from a YES ask -> maker sold (-1).
    """
    if taker_book_side == "ask":
        return 1
    if taker_book_side == "bid":
        return -1
    raise ValueError(f"unknown taker_book_side {taker_book_side!r}")


def normalize_trade(t: dict, source: str) -> dict:
    """One trade from REST (``/markets/trades``) or WS (``trade`` msg) in a common shape."""
    ts_ms = t["ts_ms"] if "ts_ms" in t else iso_to_ms(t["created_time"])
    ticker = t.get("ticker") or t.get("market_ticker")
    side = t.get("taker_book_side")
    if side is None and t.get("taker_side") in ("yes", "no"):  # legacy fallback
        side = "bid" if t["taker_side"] == "yes" else "ask"
    return {
        "kind": "trade", "source": source, "ticker": ticker, "ts_ms": int(ts_ms),
        "trade_id": t.get("trade_id"), "price": num(t.get("yes_price_dollars")),
        "size": num(t.get("count_fp")), "taker_book_side": side,
        "is_block_trade": bool(t.get("is_block_trade", False)),
    }


# ---------------------------------------------------------------------------
# Order book
# ---------------------------------------------------------------------------
@dataclass
class Book:
    """Aggregated price levels for one market, in Kalshi's bids-only form.

    ``yes`` and ``no`` map price (float dollars) -> resting size (contracts).
    """

    ticker: str
    yes: dict = field(default_factory=dict)
    no: dict = field(default_factory=dict)
    ts_ms: int | None = None

    # --- updates ---------------------------------------------------------
    def apply_snapshot(self, yes_levels, no_levels, ts_ms=None) -> None:
        """Replace the whole book. Levels are [[price_str, size_str], ...]."""
        self.yes = {num(p): num(s) for p, s in (yes_levels or []) if num(s) > 0}
        self.no = {num(p): num(s) for p, s in (no_levels or []) if num(s) > 0}
        self.ts_ms = ts_ms

    def apply_delta(self, side: str, price, delta, ts_ms=None) -> None:
        """Add ``delta`` contracts at ``price`` on the 'yes' or 'no' side."""
        levels = self.yes if side == "yes" else self.no
        p = num(price)
        new = levels.get(p, 0.0) + num(delta)
        if new > 1e-9:
            levels[p] = new
        else:
            levels.pop(p, None)
        self.ts_ms = ts_ms if ts_ms is not None else self.ts_ms

    # --- views (YES terms) -----------------------------------------------
    @property
    def best_bid(self) -> float:
        return max(self.yes) if self.yes else float("nan")

    @property
    def best_ask(self) -> float:
        return 1.0 - max(self.no) if self.no else float("nan")

    @property
    def mid(self) -> float:
        """Midpoint in YES terms; nan unless both sides have depth."""
        b, a = self.best_bid, self.best_ask
        return 0.5 * (b + a) if (b == b and a == a) else float("nan")

    @property
    def spread(self) -> float:
        return self.best_ask - self.best_bid

    def ask_levels(self) -> dict:
        """YES asks implied by NO bids: {1 - p: size}."""
        return {round(1.0 - p, 6): s for p, s in self.no.items()}


# ---------------------------------------------------------------------------
# Request signing (needed for the WebSocket; optional for REST)
# ---------------------------------------------------------------------------
ID_VARS = ("KALSHI_API_KEY_ID", "KALSHI_API_KEY", "KalshiKEY")
KEY_VARS = ("KALSHI_PRIVATE_KEY", "RSA_Private_Key")


def load_private_key(material: bytes | str):
    """Load an RSA/Ed25519 private key from PEM, or from a header-less base64 DER body.

    Environment settings often strip or never had the "-----BEGIN ... KEY-----"
    lines; the remaining base64 is DER (PKCS#1 or PKCS#8), which we decode directly.
    """
    from cryptography.hazmat.primitives import serialization

    raw = material.encode() if isinstance(material, str) else material
    text = raw.strip()
    if text.startswith(b"-----BEGIN"):
        return serialization.load_pem_private_key(text.replace(b"\\n", b"\n"), password=None)
    body = b"".join(text.replace(b"\\n", b"").split())       # drop whitespace / literal "\n"
    der = base64.b64decode(body + b"=" * (-len(body) % 4))
    try:
        return serialization.load_der_private_key(der, password=None)   # PKCS#8 or PKCS#1
    except ValueError:
        # Some PKCS#1 bodies only load through PEM wrapping.
        pem = b"-----BEGIN RSA PRIVATE KEY-----\n" + base64.encodebytes(der) + b"-----END RSA PRIVATE KEY-----\n"
        return serialization.load_pem_private_key(pem, password=None)
class Signer:
    """Signs Kalshi requests with an API key's private key (RSA or Ed25519).

    Needs the optional ``cryptography`` package (pip install -e ".[kalshi]").
    Keep the private key file outside the repo; never commit it.
    """

    def __init__(self, key_id: str, private_key: bytes | str):
        self.key_id = key_id
        self._key = load_private_key(private_key)

    @classmethod
    def from_file(cls, key_id: str, path: str) -> "Signer":
        with open(path, "rb") as f:
            return cls(key_id, f.read())

    @classmethod
    def from_env(cls, environ=None) -> "Signer | None":
        """Build a signer from environment variables, or return None.

        Key ID:      KALSHI_API_KEY_ID (also accepted: KALSHI_API_KEY, KalshiKEY)
        Private key: KALSHI_PRIVATE_KEY_PATH (a file), or the key itself in
                     KALSHI_PRIVATE_KEY / RSA_Private_Key: full PEM text, or just the
                     base64 body without the BEGIN/END lines (how keys often get
                     pasted into environment settings).
        """
        env = os.environ if environ is None else environ
        key_id = next((env[n] for n in ID_VARS if env.get(n)), None)
        if not key_id:
            return None
        path = env.get("KALSHI_PRIVATE_KEY_PATH")
        if path:
            return cls.from_file(key_id, os.path.expanduser(path))
        text = next((env[n] for n in KEY_VARS if env.get(n)), None)
        return cls(key_id, text) if text else None

    def sign(self, timestamp_ms: int, method: str, path: str) -> str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ed25519, padding

        message = f"{timestamp_ms}{method}{path.split('?')[0]}".encode()
        if isinstance(self._key, ed25519.Ed25519PrivateKey):
            sig = self._key.sign(message)
        else:
            sig = self._key.sign(
                message,
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                hashes.SHA256(),
            )
        return base64.b64encode(sig).decode()

    def headers(self, method: str, path: str) -> dict:
        ts = int(time.time() * 1000)
        return {"KALSHI-ACCESS-KEY": self.key_id, "KALSHI-ACCESS-TIMESTAMP": str(ts),
                "KALSHI-ACCESS-SIGNATURE": self.sign(ts, method, path)}


# ---------------------------------------------------------------------------
# REST client (public endpoints; standard library only)
# ---------------------------------------------------------------------------
class RestClient:
    """Minimal Kalshi REST client with exponential backoff on 429 / 5xx.

    Unauthenticated limits are not published and are charged per IP, so a
    shared IP can see 429s at any pace. Every call retries with backoff;
    callers should also tolerate an occasional ``None`` (gave up).
    """

    def __init__(self, base: str = REST_BASE, signer: Signer | None = None, timeout: float = 20.0,
                 max_retries: int = 6, user_agent: str = "bars-research/0.1"):
        self.base = base.rstrip("/")
        self.signer = signer
        self.timeout = timeout
        self.max_retries = max_retries
        self.user_agent = user_agent
        self.stats = {"requests": 0, "retries": 0, "failures": 0}

    def get(self, path: str, params: dict | None = None):
        # List values become repeated keys (?tickers=A&tickers=B), which is what
        # "explode: true" endpoints such as /markets/orderbooks expect.
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None}, doseq=True)
        url = f"{self.base}{path}" + (f"?{query}" if query else "")
        delay = 1.0
        for attempt in range(self.max_retries + 1):
            headers = {"User-Agent": self.user_agent, "Accept": "application/json"}
            if self.signer is not None:
                headers.update(self.signer.headers("GET", urllib.parse.urlparse(url).path))
            req = urllib.request.Request(url, headers=headers)
            self.stats["requests"] += 1
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504) or attempt == self.max_retries:
                    self.stats["failures"] += 1
                    if e.code in (429, 500, 502, 503, 504):
                        return None
                    raise
            except (urllib.error.URLError, OSError, http.client.HTTPException):
                # Network-level failures — DNS, timeouts, and a connection reset
                # *while reading the response* (ConnectionResetError, which is not
                # wrapped in URLError) — are all transient for a recorder.
                if attempt == self.max_retries:
                    self.stats["failures"] += 1
                    return None
            self.stats["retries"] += 1
            time.sleep(delay)
            delay = min(delay * 2, 30.0)
        return None

    # --- endpoints ---------------------------------------------------------
    def markets(self, status="open", limit=1000, max_pages=20, **filters) -> list[dict]:
        """Open markets (paginated). Filters e.g. series_ticker=, event_ticker=."""
        out, cursor = [], None
        for _ in range(max_pages):
            d = self.get("/markets", {"status": status, "limit": limit, "cursor": cursor, **filters})
            if not d:
                break
            out += d.get("markets", [])
            cursor = d.get("cursor")
            if not cursor:
                break
        return out

    def orderbooks(self, tickers: list[str]) -> dict[str, dict]:
        """Current books for up to 100 tickers per call (batched). {ticker: orderbook_fp}.

        Note: this endpoint takes ``tickers`` as a REPEATED query key; a
        comma-joined string is read as one (unknown) ticker. ``/markets``,
        by contrast, takes a comma-separated list.
        """
        out = {}
        for i in range(0, len(tickers), 100):
            d = self.get("/markets/orderbooks", {"tickers": list(tickers[i:i + 100])})
            for e in (d or {}).get("orderbooks", []):
                out[e["ticker"]] = e.get("orderbook_fp", {})
        return out

    def trades(self, min_ts: int | None = None, ticker: str | None = None, limit=1000,
               max_pages=50) -> list[dict]:
        """Public trades since ``min_ts`` (unix SECONDS), newest first, all pages.

        Returns None if even the first page could not be fetched (so callers
        can tell "no trades" from "request failed" and retry the window).
        """
        out, cursor = [], None
        for page in range(max_pages):
            d = self.get("/markets/trades", {"limit": limit, "cursor": cursor, "min_ts": min_ts, "ticker": ticker})
            if not d:
                if page == 0:
                    return None
                break
            out += d.get("trades", [])
            cursor = d.get("cursor")
            if not cursor:
                break
        return out


def select_active_markets(client: RestClient, n: int = 10, lookback_s: int = 1800,
                          mid_range=(0.10, 0.90), max_spread: float = 0.06,
                          min_minutes_to_close: float = 60.0, exclude_prefixes=("KXMVE",),
                          max_trade_pages: int = 5) -> list[dict]:
    """Pick the ``n`` most-traded markets worth calibrating on.

    Ranks tickers by contracts traded in the last ``lookback_s`` seconds (from
    the public trade feed: a few requests, instead of paging through tens of
    thousands of mostly-dead listed markets), then keeps markets that

    * are not multivariate combos (``KXMVE...``) or block trades,
    * close more than ``min_minutes_to_close`` from now (near expiry a binary
      price is pinned toward 0/1 and fills say little about a normal book),
    * have a two-sided book with mid in ``mid_range`` and spread <= ``max_spread``.
    """
    import collections

    since = int(time.time()) - lookback_s
    vol = collections.Counter()
    for t in client.trades(min_ts=since, max_pages=max_trade_pages) or []:
        tk = t.get("ticker", "")
        if t.get("is_block_trade") or tk.startswith(tuple(exclude_prefixes)):
            continue
        vol[tk] += num(t.get("count_fp"))
    candidates = [tk for tk, _ in vol.most_common(4 * n)]
    if not candidates:
        return []

    info = {}
    for i in range(0, len(candidates), 100):
        d = client.get("/markets", {"tickers": ",".join(candidates[i:i + 100])})
        for m in (d or {}).get("markets", []):
            info[m["ticker"]] = m
    books = client.orderbooks(candidates)

    rows, now = [], time.time()
    for tk in candidates:
        m, ob = info.get(tk, {}), books.get(tk)
        if ob is None:
            continue
        b = Book(tk)
        b.apply_snapshot(ob.get("yes_dollars"), ob.get("no_dollars"))
        mid, spr = b.mid, b.spread
        close = m.get("close_time")
        minutes_left = (iso_to_ms(close) / 1000 - now) / 60 if close else float("inf")
        if not (mid == mid) or not (mid_range[0] <= mid <= mid_range[1]) or spr > max_spread:
            continue
        if minutes_left < min_minutes_to_close:
            continue
        rows.append({"ticker": tk, "title": m.get("title", ""), "event_ticker": m.get("event_ticker"),
                     "recent_contracts": vol[tk], "lookback_s": lookback_s, "mid": mid,
                     "spread": spr, "close_time": close, "minutes_to_close": minutes_left})
    rows.sort(key=lambda r: -r["recent_contracts"])
    return rows[:n]
