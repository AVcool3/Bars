"""The MCP tool wrapper: tools are registered and the verdict sentence is safe on nulls."""
import asyncio

import pytest

pytest.importorskip("mcp")
from bars import mcp_server as M   # noqa: E402


def test_tools_registered():
    names = {t.name for t in asyncio.run(M.server.list_tools())}
    assert {"check_odds", "explain_grades"} <= names


def test_verdict_handles_missing_fields():
    assert "No usable price" in M.verdict({"price": None})
    v = M.verdict({"price": 0.62, "grade": "B", "interval_90": [0.55, 0.7],
                   "sources": [{"name": "Kalshi", "price": 0.62}, {"name": "Polymarket", "price": 0.6}],
                   "disagreement": {"level": "low"}, "warnings": ["last trade 30 h ago"]})
    assert "grade B" in v and "Polymarket 60%" in v and "30 h" in v
    assert "nan" not in M.verdict({"price": 0.5, "grade": None, "interval_90": None, "sources": [],
                                   "warnings": []}).lower()


def test_check_odds_with_fake_fetchers(monkeypatch):
    from bars.live import Fetchers, Models
    import pandas as pd
    fake = Fetchers(trades=lambda v, i, s: pd.DataFrame(columns=["ts", "price", "size", "side"]),
                    market=lambda v, i: {"title": "t", "price": 0.4})
    monkeypatch.setattr(M, "_deps", lambda: (fake, Models()))
    r = M.check_odds("Kalshi", " X ")
    assert r["market"]["venue"] == "kalshi" and r["price"] == 0.4 and "verdict" in r
