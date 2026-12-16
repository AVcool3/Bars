"""The MCP tool wrapper: tools are registered and the verdict sentence is safe on nulls."""
import asyncio

import pytest

pytest.importorskip("mcp")
from bars import mcp_server as M   # noqa: E402


def test_tools_registered():
    names = {t.name for t in asyncio.run(M.server.list_tools())}
    assert {"check_odds", "explain_grades", "verify_claim"} <= names


def test_tool_text_does_not_present_the_tier_as_accuracy():
    tools = {t.name: t for t in asyncio.run(M.server.list_tools())}
    d = tools["check_odds"].description.lower()
    assert "liquidity" in d and "consensus" in d and "disagreement" in d
    instr = M.server.instructions.lower()
    assert "weak evidence" not in d and "weak evidence" not in instr      # the old accuracy claim
    assert "liquidity tier" in instr and "not shown to predict" in instr
    assert "verify_claim" in M.server.instructions
    assert "did not predict" in M.explain_grades()["caveat"]


def test_verdict_handles_missing_fields():
    assert "No usable price" in M.verdict({"price": None})
    v = M.verdict({"price": 0.62, "grade": "B",
                   "sources": [{"name": "Kalshi", "price": 0.62}, {"name": "Polymarket", "price": 0.6}],
                   "consensus": {"price": 0.61, "method": "equal-weight log-odds pool", "n_sources": 2},
                   "disagreement": {"value": 0.02, "level": "low", "measure": "range"},
                   "warnings": ["last trade 30 h ago"]})
    assert "Polymarket 60%" in v and "consensus 61%" in v and "2 points, low" in v and "30 h" in v
    assert "liquidity tier B" in v and "not accuracy" in v
    bare = M.verdict({"price": 0.5, "grade": None, "historical_frequency": None, "sources": [],
                      "consensus": None, "disagreement": {"value": None, "level": None, "measure": "range"},
                      "warnings": []}).lower()
    assert "nan" not in bare and "none" not in bare


def test_verify_claim_degrades_when_verifier_is_missing(monkeypatch):
    def missing():
        raise ImportError("no verify fetchers")
    monkeypatch.setattr(M, "_verify_deps", missing)
    r = M.verify_claim("Markets imply 60%", "kalshi", "X")
    assert r["verdict"] == "cannot_verify" and r["available"] is False


def test_check_odds_with_fake_fetchers(monkeypatch):
    from bars.live import Fetchers, Models
    import pandas as pd
    fake = Fetchers(trades=lambda v, i, s: pd.DataFrame(columns=["ts", "price", "size", "side"]),
                    market=lambda v, i: {"title": "t", "price": 0.4})
    monkeypatch.setattr(M, "_deps", lambda: (fake, Models()))
    r = M.check_odds("Kalshi", " X ")
    assert r["market"]["venue"] == "kalshi" and r["price"] == 0.4 and "verdict" in r
