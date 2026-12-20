"""Tests for bars/claim_reader.py (the language-model sentence reader).

All offline. A FakeClient stands in for ``anthropic.Anthropic()`` and returns a
canned JSON reading, so these tests check OUR side: the request we send, how a
reading is validated, cached and fed into verify(), and the fallback to the
regex rules. They do not test how well the model reads; the benchmark does that.
"""
import json
import math
from types import SimpleNamespace

import pytest

from bars import claim_reader as R
from bars import verify as V

from tests.test_verify import NOW, SIBLINGS, contract, fetchers


def reading(**kw):
    """A complete, valid reading; override any field."""
    base = {"probability": 64, "probability_derived": False, "bound": "exact", "negated": False,
            "fed_decision": None, "event_months": [], "thresholds": [], "price_seen_at": None, "notes": ""}
    base.update(kw)
    return base


class FakeClient:
    """Mimics client.beta.messages.create(); records every call."""

    def __init__(self, payload=None, stop_reason="end_turn", model=R.MODEL, text=None):
        self.calls = []
        outer = self

        class _Messages:
            def create(self, **kw):
                outer.calls.append(kw)
                body = text if text is not None else json.dumps(payload)
                return SimpleNamespace(stop_reason=stop_reason, stop_details=None, model=model,
                                       content=[SimpleNamespace(type="thinking", thinking=""),
                                                SimpleNamespace(type="text", text=body)])

        self.beta = SimpleNamespace(messages=_Messages())


@pytest.fixture
def cache(tmp_path):
    return tmp_path / "cache.jsonl"


# --- the request ---------------------------------------------------------------------

def test_request_uses_structured_output_adaptive_thinking_and_fallbacks(cache):
    fc = FakeClient(reading())
    R.read_claim("64% chance the Fed cuts", market_title="Fed March", client=fc, cache=cache)
    kw = fc.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["thinking"] == {"type": "adaptive"}
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["format"]["schema"] is R.SCHEMA
    assert kw["output_config"]["effort"] == R.EFFORT
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    msg = kw["messages"][0]["content"]
    assert "Sentence: 64% chance the Fed cuts" in msg and "Market being checked: Fed March" in msg


def test_schema_requires_every_field_and_forbids_extras():
    assert set(R.SCHEMA["required"]) == set(R.SCHEMA["properties"])
    assert R.SCHEMA["additionalProperties"] is False


# --- caching ---------------------------------------------------------------------------

def test_second_read_comes_from_cache_without_calling_the_model(cache):
    fc = FakeClient(reading(probability=82))
    a = R.read_claim("Eighty-two percent ...", client=fc, cache=cache)
    b = R.read_claim("Eighty-two percent ...", client=fc, cache=cache)
    assert a["source"] == "llm" and b["source"] == "cache"
    assert a["probability"] == b["probability"] == 82
    assert len(fc.calls) == 1


def test_cache_key_changes_with_market_and_prompt_version(monkeypatch):
    k1 = R.cache_key("s", "market A")
    assert k1 != R.cache_key("s", "market B")
    monkeypatch.setattr(R, "PROMPT_VERSION", "reader-test")
    assert k1 != R.cache_key("s", "market A")


# --- failures ---------------------------------------------------------------------------

def test_no_client_falls_back_to_rules_and_says_why(cache):
    class Boom:
        @property
        def beta(self):
            raise RuntimeError("no key")
    r = R.read_claim("64% chance the Fed cuts", client=Boom(), cache=cache)
    assert r["source"] == "rules" and "no key" in r["error"]
    assert r["probability"] == 64 and r["fed_decision"]["direction"] == "cut"


@pytest.mark.parametrize("kw", [dict(stop_reason="refusal"), dict(stop_reason="max_tokens"), dict(text="not json")])
def test_strict_mode_raises_instead_of_falling_back(cache, kw):
    fc = FakeClient(reading(), **kw)
    with pytest.raises(R.ReaderError):
        R.read_claim("x 50%", client=fc, cache=cache, strict=True)
    assert not cache.exists()                     # a failed read is never cached


def test_out_of_range_probability_is_rejected(cache):
    with pytest.raises(R.ReaderError):
        R.read_claim("x", client=FakeClient(reading(probability=140)), cache=cache, strict=True)


def test_hold_is_normalised_to_zero_bp(cache):
    r = R.read_claim("x", client=FakeClient(reading(fed_decision={"direction": "hold", "min_bp": 25, "max_bp": None})),
                     cache=cache)
    assert r["fed_decision"] == {"direction": "hold", "min_bp": 0, "max_bp": 0}


# --- translation into verify.py's terms --------------------------------------------------

def test_to_verifier_maps_fields():
    t = R.to_verifier(reading(probability=58, bound="at_least",
                              fed_decision={"direction": "cut", "min_bp": 25, "max_bp": None},
                              event_months=["March"], thresholds=[4.1], negated=True))
    assert t == {"stated": 0.58, "bound": ">=", "fed": ("C", 25.0, math.inf), "months": {"march"},
                 "thresholds": {4.1}, "negated": True}


def test_rules_reading_matches_the_old_parser():
    r = R.rules_reading("Kalshi traders give more than 80% odds of a 25 bp cut in March")
    assert r["probability"] == 80 and r["bound"] == "at_least"
    assert r["fed_decision"] == {"direction": "cut", "min_bp": 25, "max_bp": 25}
    assert r["event_months"] == ["march"]


# --- the benchmark's misreadings, fixed by a reading -------------------------------------
# Each case: the regex rules got the sentence wrong; the reading (what a correct
# model returns) makes verify() give the right answer. Same market in both runs.

def _run(sentence, c, rd=None, siblings=()):
    return V.verify("kalshi", "X", fetchers(c, siblings=siblings), claim=sentence, now=NOW, reading=rd)


def test_spelled_out_number():
    c = contract(title="Will a Democrat win the NYC mayor race?", label="Democratic party",
                 rules="Resolves Yes if a Democrat wins.", bid=0.81, ask=0.83, last=0.82)
    s = "Eighty-two percent of bettors predicted a Democrat will win, with 12% for Eric Adams."
    assert _run(s, c)["verdict"] == "needs_correction"            # rules read 12%
    assert _run(s, c, reading(probability=82))["verdict"] == "ok"


def test_from_x_to_y_with_a_change_in_between():
    c = contract(title="US military action against Iran before July?", label="Yes",
                 rules="Resolves Yes if the US takes military action against Iran before July 1.",
                 bid=0.66, ask=0.68, last=0.67)
    s = "the Polymarket odds for U.S. action against Iran rose 32% from 35% on March 31 to 67% by June 16."
    assert _run(s, c)["verdict"] == "needs_correction"
    assert _run(s, c, reading(probability=67, price_seen_at="by June 16"))["verdict"] == "ok"


def test_price_seen_month_is_not_the_event_month():
    c = contract(title="US x Venezuela military engagement by December 31?", label="December 31",
                 rules="Resolves Yes if ... by December 31.", bid=0.64, ask=0.66, last=0.65)
    s = "Back on November 1, on Polymarket, the odds of a US military strike were 65%."
    assert _run(s, c)["verdict"] == "needs_correction"            # rules: November vs December
    rd = reading(probability=65, event_months=[], price_seen_at="Back on November 1")
    assert _run(s, c, rd)["verdict"] == "ok"


def test_count_of_hikes_is_not_a_single_meeting_decision():
    c = contract(title="Will 2 Fed rate hikes happen in 2026?", label="2 (50 bps)",
                 rules="Resolves Yes if exactly 2 hikes in 2026.", bid=0.65, ask=0.67, last=0.66)
    s = "Polymarket prices a 66% chance of exactly two 2026 Fed hikes."
    assert _run(s, c)["verdict"] == "needs_correction"
    assert _run(s, c, reading(probability=66, fed_decision=None))["verdict"] == "ok"


def test_event_threshold_is_not_the_probability():
    """The benchmark's injected copy: the sentence says 51% but the market is at 66%.
    The rules read '"Above 4.1%"' as "more than 4.1%", which 66% satisfies, and
    missed the error. Read correctly (51%, threshold 4.1), it is caught."""
    c = contract(title="Unemployment rate in October?", label="Above 4.1%",
                 rules="Resolves Yes if the rate is above 4.1%.", bid=0.65, ask=0.67, last=0.66)
    s = 'The crucial battleground lies at the "Above 4.1%" line, which trades with 51% implied probability.'
    assert _run(s, c)["verdict"] == "ok"                          # rules: missed
    assert _run(s, c, reading(probability=51, thresholds=[4.1]))["verdict"] == "needs_correction"


def test_reading_still_catches_a_single_bucket_quoted_as_any_cut():
    """The product's headline case must survive the new reader: "58% the Fed cuts"
    when any cut adds up to 64% is still flagged."""
    s = "Prediction markets imply a 58% probability that the Federal Reserve cuts rates in March"
    rd = reading(probability=58, fed_decision={"direction": "cut", "min_bp": 25, "max_bp": None},
                 event_months=["march"])
    res = _run(s, contract(), rd, siblings=SIBLINGS)
    assert res["verdict"] == "needs_correction"
    assert res["reading"]["probability"] == 58


def test_stated_probability_argument_still_wins_over_the_reading():
    res = V.verify("kalshi", "X", fetchers(), claim="whatever", now=NOW, stated_probability=0.58,
                   reading=reading(probability=10))
    assert res["stated_probability"] == 0.58


def test_reader_for_is_told_the_contract_verify_fetched(cache):
    fc = FakeClient(reading(probability=58))
    res = V.verify("kalshi", "X", fetchers(), claim="58% chance of a quarter-point cut in March", now=NOW,
                   reader=R.reader_for(client=fc, cache=cache, published="2026-12-16"))
    msg = fc.calls[0]["messages"][0]["content"]
    assert "Market being checked: Will the Federal Reserve Cut rates by 25bps" in msg
    assert "Outcome being checked: Cut 25bps" in msg and "Article published: 2026-12-16" in msg
    assert res["reading"]["source"] == "llm" and res["stated_probability"] == 0.58


def test_key_alias_is_used_when_the_standard_name_is_missing(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("anthro_key", "sk-test-not-real")
    assert R.make_client().api_key == "sk-test-not-real"


def test_key_alias_ignores_letter_case(monkeypatch):
    # The key was saved in the cloud environment as "Anthropic_API_KEY".
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("anthro_key", raising=False)
    monkeypatch.setenv("Anthropic_API_KEY", "sk-test-not-real-2")
    assert R.make_client().api_key == "sk-test-not-real-2"


def test_key_under_the_neutral_name(monkeypatch):
    # BARS_LLM_KEY: a name with no "anthropic" in it, for cloud sessions.
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "anthro_key", "Anthropic_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BARS_LLM_KEY", "sk-test-not-real-3")
    assert R.make_client().api_key == "sk-test-not-real-3"
