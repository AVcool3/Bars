"""Error Bars as an MCP tool, so any AI agent can check a price before acting on it.

Why this matters: agents increasingly read prediction-market odds ("the market
says 62%") and act on them. This server gives them one call that answers
"how much should I trust that number?", with the grade, error bars, other
venues' prices and plain-language warnings.

Run (stdio, for Claude Desktop / Claude Code / any MCP client):
    python -m bars.mcp_server

Claude Code:
    claude mcp add error-bars -- python -m bars.mcp_server

Tools
-----
check_odds(venue, market_id)  -> the full reliability object + a one-line verdict
explain_grades()              -> what A/B/C/D mean and how they were validated
"""

from __future__ import annotations

import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from .live import Models, reliability

server = MCPServer(
    name="error-bars",
    instructions=("Before quoting or acting on a prediction-market probability (Kalshi, Polymarket, "
                  "Gemini), call check_odds. Report the grade and the 90% band alongside the price, and "
                  "mention any warnings. Treat grade D prices as weak evidence."),
)

_state: dict = {}


def _deps():
    """Load models and real fetchers once (lazily, so importing this file is cheap)."""
    if not _state:
        from .api.fetchers import real
        _state["fetch"], _state["models"] = real(), Models.load()
    return _state["fetch"], _state["models"]


def verdict(r: dict) -> str:
    """One sentence an agent can repeat to a person."""
    p, g, band = r.get("price"), r.get("grade"), r.get("interval_90")
    if p is None:
        return "No usable price for this market."
    s = f"Price {p:.0%}"
    if g:
        s += f", reliability grade {g}"
    if band:
        s += f"; markets like this resolved YES {band[0]:.0%}–{band[1]:.0%} of the time (90% band)"
    others = [x for x in r.get("sources", [])[1:] if x.get("price") is not None]
    if others:
        s += "; " + ", ".join(f"{x['name']} {x['price']:.0%}" for x in others)
        s += f" (disagreement {r['disagreement']['level']})"
    if r.get("warnings"):
        s += ". Warnings: " + "; ".join(r["warnings"])
    return s + "."


@server.tool(description="Grade a prediction-market price: reliability grade A-D, 90% error band, "
                         "prices for the same question on other venues/options, and warnings. "
                         "venue: kalshi | polymarket | gemini. market_id: Kalshi ticker, Polymarket "
                         "conditionId (0x...), or Gemini instrumentSymbol.")
def check_odds(venue: str, market_id: str) -> dict:
    fetch, models = _deps()
    r = reliability(venue.lower().strip(), market_id.strip(), fetch, models)
    return {"verdict": verdict(r), **r}


@server.tool(description="Explain what the Error Bars grades mean and how well they were validated.")
def explain_grades() -> dict:
    res = Path(__file__).resolve().parents[1] / "reports" / "phase0_results.json"
    summary = None
    if res.exists():
        d = json.loads(res.read_text())
        summary = [{k: h.get(k) for k in ("id", "title", "estimate", "ci", "passed")} for h in d["hypotheses"]]
    return {
        "grades": {"A": "deepest, most active quarter of markets on that venue",
                   "B": "second quarter", "C": "third quarter",
                   "D": "thinnest quarter: price can be moved cheaply or is stale"},
        "inputs": ["7-day dollar volume", "trade count", "time since last trade", "price impact (Amihud)",
                   "effective spread (Roll)", "quoted spread", "concentration of volume"],
        "validation": summary or "Phase 0 backtest not run yet",
        "caveat": "The grade measures how much evidence is behind a price, not whether the price is right.",
    }


if __name__ == "__main__":
    server.run("stdio")
