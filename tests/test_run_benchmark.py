"""Tests for the claim-benchmark scoring (scripts/run_benchmark.py): the rates the
report quotes, and that the bootstrap resamples whole articles."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("run_benchmark", Path(__file__).resolve().parents[1] / "scripts/run_benchmark.py")
RB = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RB)


def row(i, label, verdict, url=None, topic="fed"):
    return {"id": f"c{i}", "url": url or f"u{i}", "topic": topic, "sponsored": False,
            "label": label, "verdict": verdict}


def test_rates_basic():
    rows = [row(1, "wrong_number", "needs_correction"), row(2, "stale", "ok"),
            row(3, "wrong_contract", "cannot_verify"), row(4, "correct", "ok"),
            row(5, "correct", "needs_correction"), row(6, "unidentifiable", None)]
    m = RB.rates(rows)
    assert (m["identifiable"], m["errors"], m["correct"], m["unidentifiable"]) == (5, 3, 2, 1)
    assert m["error_rate"] == 3 / 5
    assert m["recall"] == 1 / 3                  # cannot_verify is NOT a flag
    assert m["false_alarm_rate"] == 1 / 2
    assert m["cannot_verify_rate"] == 1 / 5


def test_rates_empty_groups_are_none():
    m = RB.rates([row(1, "correct", "ok")])
    assert m["recall"] is None and m["false_alarm_rate"] == 0


def test_bootstrap_keeps_articles_together():
    # One article with two errors, both caught; another with one error, missed.
    rows = [row(1, "stale", "needs_correction", url="A"), row(2, "stale", "needs_correction", url="A"),
            row(3, "stale", "ok", url="B")]
    ci = RB.bootstrap(rows, b=400)
    lo, hi = ci["recall"]
    # Resampling articles, recall can only be 0, 2/3 or 1 (never 1/2, which
    # would need a sentence-level split of article A).
    assert lo == 0.0 and hi == 1.0


def test_summarise_bar():
    rows = [row(i, "wrong_number", "needs_correction") for i in range(8)] + \
           [row(10 + i, "correct", "ok") for i in range(9)] + [row(30, "correct", "needs_correction")]
    s = RB.summarise(rows)
    assert s["recall"] == 1.0 and abs(s["false_alarm_rate"] - 0.1) < 1e-12 and s["bar"]["met"]
    assert s["by_label"]["correct"] == {"n": 10, "flagged": 1, "cannot_verify": 0}


def test_reference_time_date_only_is_noon_eastern():
    from bars import history as H
    c = {"time_shown": False, "published_at": "2025-11-26T13:51:26-05:00"}
    assert RB.reference_time(c) == H.parse_when("2025-11-26")[0]
    c2 = {"time_shown": True, "published_at": "2025-11-26T13:51:26-05:00"}
    assert RB.reference_time(c2) == H.parse_when("2025-11-26T13:51:26-05:00")[0]


# --- label agreement (scripts/bench_agree.py) ----------------------------------------
spec2 = importlib.util.spec_from_file_location("bench_agree", Path(__file__).resolve().parents[1] / "scripts/bench_agree.py")
AG = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(AG)


def lab(label, venue="kalshi", mid="X"):
    return {"primary_label": label, "venue": venue, "market_id": mid}


def test_kappa_perfect_and_chance():
    assert AG.kappa([("a", "a"), ("b", "b")]) == 1.0
    assert AG.kappa([("a", "b"), ("b", "a")]) == -1.0


def test_compare_flags_label_or_market_disagreement():
    A = {"1": lab("correct"), "2": lab("stale"), "3": lab("correct", mid="Y"), "4": lab("unidentifiable", None, None)}
    Bp = {"1": lab("correct"), "2": lab("wrong_number"), "3": lab("correct", mid="Z"), "4": lab("unidentifiable", None, None)}
    stats, dis = AG.compare(A, Bp, ["1", "2", "3", "4"])
    assert dis == ["2", "3"]
    assert stats["primary_label_agreement"] == 0.75
    assert stats["error_vs_correct_agreement"] == 1.0     # stale vs wrong_number are both errors
    assert stats["market_agreement_when_both_identified"] == 2 / 3


def test_checked_time():
    from bars import history as H
    c = {"time_shown": True, "published_at": "2025-11-26T13:51:26-05:00"}
    pub = H.parse_when("2025-11-26T13:51:26-05:00")[0]
    assert RB.checked_time(c, {"reference_time": "2025-11-26T13:51:26-05:00"}) == (pub, False)
    assert RB.checked_time(c, {}) == (pub, False)
    t, dated = RB.checked_time(c, {"reference_time": "2025-11-01"})        # "back on Nov 1"
    assert dated and t == H.parse_when("2025-11-01")[0]
    t, dated = RB.checked_time(c, {"reference_time": "2025-11-26T09:00:00-05:00"})   # "as of 9 a.m."
    assert dated
    # Date-only page printed Jan 2; metadata time is Jan 1 21:00 ET: not "dated".
    c2 = {"time_shown": False, "published_at": "2026-01-02T02:00:00Z"}
    t, dated = RB.checked_time(c2, {"reference_time": "2026-01-02"})
    assert not dated and t == H.parse_when("2026-01-02")[0]


def test_reference_time_uses_the_eastern_date():
    from bars import history as H
    c = {"time_shown": False, "published_at": "2026-02-27T04:15:00Z"}   # 23:15 ET on the 26th
    assert RB.reference_time(c) == H.parse_when("2026-02-26")[0]


# --- injected-error set (scripts/bench_perturb.py) -------------------------------------
spec3 = importlib.util.spec_from_file_location("bench_perturb", Path(__file__).resolve().parents[1] / "scripts/bench_perturb.py")
PB = importlib.util.module_from_spec(spec3)
spec3.loader.exec_module(PB)


def test_injected_value_moves_away_and_clamps():
    assert PB.injected_value(0.72) == 0.57 and PB.injected_value(0.20) == 0.35
    assert PB.injected_value(0.10) == 0.25


def test_number_spans_matches_forms():
    assert len(PB.number_spans("Kalshi puts it at 25.2% now", 0.252)) == 1
    assert len(PB.number_spans("a 64 percent chance", 0.64)) == 1
    assert len(PB.number_spans("trading at 35 cents", 0.35)) == 1
    assert PB.number_spans("in 2064, 64 points", 0.64) == []          # no unit, no match
    assert len(PB.number_spans("64% then 64%", 0.64)) == 2


def test_build_keeps_only_clear_wrong_numbers():
    ev = {"bid": 0.70, "ask": 0.72, "window_low": 0.69, "window_high": 0.73, "prior72_low": 0.66, "prior72_high": 0.74}
    claims = [{"id": "c1", "split": "dev", "url": "u", "topic": "t", "sentence": "Kalshi gives 72% odds."},
              {"id": "c2", "split": "dev", "url": "u", "topic": "t", "sentence": "Kalshi gives 72% odds."}]
    labels = {"c1": {"primary_label": "correct", "stated_probability": 0.72, "evidence": ev},
              "c2": {"primary_label": "correct", "stated_probability": 0.72,
                     "evidence": dict(ev, prior72_low=0.50)}}       # 57% was seen in the 72 h: skip
    rows, skipped = PB.build(claims, labels)
    assert [r["sentence"] for r in rows] == ["Kalshi gives 57% odds."]
    assert skipped["inside_interval"] == 1


def test_is_date_only():
    c = {"time_shown": True, "published_at": "2026-09-16T10:00:00-04:00"}
    assert RB.is_date_only(c, {"reference_time": "2024-11-06T12:00:00-05:00"}, dated=True)
    assert not RB.is_date_only(c, {"reference_time": "2026-09-16T08:00:00-04:00"}, dated=True)
    assert RB.is_date_only(c, {"reference_time": "2024-11-06"}, dated=True)
    assert not RB.is_date_only(c, {"reference_time": "2026-09-16T10:00:00-04:00"}, dated=False)
    assert RB.is_date_only(dict(c, time_shown=False), {}, dated=False)


def test_bound_sentences_are_not_injected():
    ev = {"bid": 0.74, "ask": 0.76, "window_low": 0.74, "window_high": 0.79, "prior72_low": 0.74, "prior72_high": 0.79}
    claims = [{"id": "c1", "split": "dev", "url": "u", "topic": "t", "sentence": "an advantage of more than 80 percent"}]
    rows, skipped = PB.build(claims, {"c1": {"primary_label": "correct", "stated_probability": 0.8, "evidence": ev}})
    assert rows == [] and skipped["bound"] == 1
