"""Error Bars as an MCP server, so any AI agent can check a price before quoting it.

Why this matters: agents increasingly read prediction-market odds ("the market
says 62%") and repeat or act on them. This server gives them the context a
careful reader would want: the live price, other venues' prices for the same
question (consensus and disagreement), how actively the market trades, and
plain-language warnings (stale price, thin trading, ...).

What it does NOT claim: the A-D letter is a *liquidity tier* that describes
recent trading activity. It was tested three times (pre-registered) and did
not predict which prices turn out wrong, so the tool text below tells agents
not to treat it as an accuracy or trust score. Keep that wording in sync with
``GRADE_MEANING`` in bars/live.py if you change either.

Run (stdio, for Claude Desktop / Claude Code / any MCP client):
    python -m bars.mcp_server

Claude Code:
    claude mcp add error-bars -- python -m bars.mcp_server

Tools
-----
check_odds(venue, market_id)        -> the full reliability object + a one-line summary
verify_claim(claim, venue, market_id, ...) -> checks a sentence about a market before
                                       publishing (same engine as POST /v1/verify)
explain_grades()                    -> what the liquidity tiers mean and how they were tested
"""

from __future__ import annotations

import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from .live import GRADE_MEANING, Models, reliability

# Server-level instructions: shown to the agent once, before any tool call.
server = MCPServer(
    name="error-bars",
    instructions=(
        "Before quoting or acting on a prediction-market probability (Kalshi, Polymarket, Gemini), "
        "call check_odds. Quote the price together with the consensus across venues and the "
        "disagreement between them (a range in percentage points), check freshness (time since the "
        "last trade, warnings) and read the market's settlement terms: they often differ from the "
        "headline (e.g. 'exactly a 25 bp cut' vs 'any cut'). The A-D letter is a liquidity tier: it "
        "describes recent trading activity only and was NOT shown to predict whether a price is "
        "accurate, so never present it as a trust or accuracy grade. Before publishing a sentence "
        "about a market, call verify_claim (or POST /v1/verify) and use its suggested text."
    ),
)

_state: dict = {}


def _deps():
    """Load models and real fetchers once (lazily, so importing this file is cheap)."""
    if not _state:
        from .api.fetchers import real
        _state["fetch"], _state["models"] = real(), Models.load()
    return _state["fetch"], _state["models"]


def verdict(r: dict) -> str:
    """One sentence an agent can repeat to a person.

    Leads with price, consensus and disagreement (what a reader can act on);
    mentions the liquidity tier only as a description of trading activity.
    Every field may be missing or null; the sentence never prints "nan"/"None".
    """
    p = r.get("price")
    if p is None:
        return "No usable price for this market."
    s = f"Price {p:.0%}"
    others = [x for x in (r.get("sources") or [])[1:] if x.get("price") is not None]
    if others:
        s += "; " + ", ".join(f"{x['name']} {x['price']:.0%}" for x in others)
    cons = r.get("consensus") or {}
    if cons.get("price") is not None:
        s += f"; consensus {cons['price']:.0%} across {cons.get('n_sources', len(others) + 1)} sources"
    dis = r.get("disagreement") or {}
    if dis.get("value") is not None:
        s += f" (disagreement {dis['value'] * 100:.0f} points, {dis.get('level')})"
    elif dis.get("level"):
        s += f" (disagreement {dis['level']})"
    g = r.get("grade")
    if g:
        s += f"; liquidity tier {g} (describes trading activity, not accuracy)"
    if r.get("warnings"):
        s += ". Warnings: " + "; ".join(r["warnings"])
    return s + "."


@server.tool(description=(
    "Check a prediction-market price before quoting it: the live price, prices for the same "
    "question on other venues or options, an equal-weight consensus and the disagreement between "
    "sources (range in probability), freshness and other warnings, and a liquidity tier A-D. "
    "The tier describes recent trading activity only; it was tested and did not predict which "
    "prices turn out wrong, so do not use it as an accuracy score. Quote the consensus and the "
    "disagreement, check freshness and the market's settlement terms. "
    "venue: kalshi | polymarket | gemini. market_id: Kalshi ticker, Polymarket conditionId "
    "(0x...), or Gemini instrumentSymbol."))
def check_odds(venue: str, market_id: str) -> dict:
    fetch, models = _deps()
    r = reliability(venue.lower().strip(), market_id.strip(), fetch, models)
    return {"verdict": verdict(r), **r}


def _verify_deps():
    """Real fetchers for the verifier, loaded lazily (they may not be installed yet)."""
    if "verify_fetch" not in _state:
        from .api.verify_fetchers import real   # written alongside bars/verify.py
        _state["verify_fetch"] = real()
    return _state["verify_fetch"]


@server.tool(description=(
    "Check a sentence about a prediction market BEFORE publishing or acting on it (same engine as "
    "POST /v1/verify). Compares the stated probability with the live bid/ask/last, checks the "
    "price is fresh, the market is still open, the wording matches the contract's settlement "
    "terms, and whether other venues agree. Returns a verdict (ok | needs_correction | "
    "cannot_verify), each check with details, and a corrected suggested_text. "
    "claim: the sentence. venue: kalshi | polymarket | gemini. market_id: the venue's id. "
    "stated_probability (0-1) optional if the sentence's number is ambiguous; stated_as_of (ISO "
    "time) optional, when the number was quoted. reader: 'rules' (default) or 'model' (reads the "
    "sentence with Claude; needs ANTHROPIC_API_KEY where this server runs)."))
def verify_claim(claim: str, venue: str, market_id: str, stated_probability: float | None = None,
                 stated_as_of: str | None = None, reader: str = "rules") -> dict:
    # Imported here, not at the top: bars/verify.py is a separate component,
    # and the MCP server must still start (check_odds must still work) if it
    # or its fetchers are missing from an installation.
    try:
        from .verify import verify
        fetch = _verify_deps()
    except ImportError as e:
        return {"verdict": "cannot_verify", "available": False,
                "headline": f"verify_claim is not available in this installation ({e}).",
                "checks": []}
    read = None
    if reader == "model":
        from .claim_reader import reader_for
        read = reader_for(published=stated_as_of)
    return verify(venue.lower().strip(), market_id.strip(), fetch, claim=claim,
                  stated_probability=stated_probability, stated_as_of=stated_as_of, reader=read)


@server.tool(description="Explain what the Error Bars liquidity tiers (A-D) mean and what testing found.")
def explain_grades() -> dict:
    from . import paths      # installed copy if present, else the repo file
    res = paths.report_path("phase0_results.json")
    summary = None
    if res.exists():
        d = json.loads(res.read_text())
        summary = [{k: h.get(k) for k in ("id", "title", "estimate", "ci", "passed")} for h in d["hypotheses"]]
    return {
        "meaning": GRADE_MEANING,
        "grades": {"A": "most actively traded quarter of markets on that venue (last 7 days)",
                   "B": "second quarter", "C": "third quarter",
                   "D": "least actively traded quarter: few trades, little volume, or a stale last trade"},
        "inputs": ["7-day dollar volume", "trade count", "time since last trade", "price impact (Amihud)",
                   "effective spread (Roll)", "quoted spread", "concentration of volume"],
        "no_tier": "Markets with fewer than 5 trades in 7 days, or with any input missing, get no tier.",
        "validation": summary or "Phase 0 backtest not run yet",
        "caveat": ("The tier describes liquidity only. In three pre-registered tests it did not predict "
                   "which prices turn out wrong; do not use it as an accuracy or trust score. Quote the "
                   "consensus and disagreement across venues, check freshness and settlement terms, and "
                   "use verify_claim before publishing a sentence about a market."),
    }


if __name__ == "__main__":
    server.run("stdio")
