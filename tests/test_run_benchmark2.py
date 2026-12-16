"""Tests for the pure scoring parts of scripts/run_benchmark2.py (benchmark 2)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_benchmark2 as RB2  # noqa: E402


def test_reading_right_number_and_bound():
    lab = {"stated_probability": 0.67, "stated_bound": "exact"}
    assert RB2.reading_right(0.67, "exact", lab)
    assert RB2.reading_right(0.674, None, lab)                 # within 0.5 pt; None bound = exact
    assert not RB2.reading_right(0.32, "exact", lab)           # the change, not the price
    assert not RB2.reading_right(0.67, "at_least", lab)        # wrong bound
    assert RB2.reading_right(0.67, "at_least", lab, check_bound=False)


def test_reading_right_when_sentence_gives_no_number():
    lab = {"stated_probability": None}
    assert RB2.reading_right(None, None, lab)
    assert not RB2.reading_right(0.5, None, lab)


def _rows():
    # article u1: both right; u2: only llm right; u3: both wrong
    mk = lambda i, u, r, l: {"id": i, "url": u, "label": "correct", "rules_right": r, "llm_right": l}
    return [mk("a", "u1", True, True), mk("b", "u2", False, True), mk("c", "u2", False, True),
            mk("d", "u3", False, False)]


def test_accuracy_and_paired_difference():
    acc = RB2.accuracy_with_ci(_rows(), b=500)
    assert acc["n"] == 4 and acc["rules"] == 0.25 and acc["llm"] == 0.75 and acc["diff"] == 0.5
    assert acc["llm_only_right"] == ["b", "c"] and acc["both_wrong"] == ["d"]
    lo, hi = acc["ci95"]["diff"]
    assert 0 <= lo <= 0.5 <= hi <= 1


def test_bar_needs_all_three_conditions():
    acc = {"n": 10, "ci95": {"diff": [0.02, 0.2]}}
    e2e = {"llm": {"false_alarm_rate": 0.05}, "rules": {"false_alarm_rate": 0.1}}
    inj = {"llm": {"recall": 0.95}, "rules": {"recall": 0.97}}
    assert RB2.bar(acc, e2e, inj)["met"]
    assert not RB2.bar({"n": 10, "ci95": {"diff": [-0.01, 0.2]}}, e2e, inj)["met"]      # CI touches 0
    assert not RB2.bar(acc, {"llm": {"false_alarm_rate": 0.12}}, inj)["met"]           # too many alarms
    assert not RB2.bar(acc, e2e, {"llm": {"recall": 0.91}, "rules": {"recall": 0.99}})["met"]  # >5 pt worse


def test_ranges_are_left_out_of_reading_accuracy():
    # A labelled range has no single right number (protocol §1), so the row is dropped.
    claims = [{"id": "r1", "url": "u1"}, {"id": "r2", "url": "u2"}]
    labels = {"r1": {"primary_label": "correct", "stated_probability": 0.55, "stated_range": [0.53, 0.57]},
              "r2": {"primary_label": "correct", "stated_probability": 0.40}}
    res = {"rules": {"r1": {"stated_probability": 0.55, "reading": {}}, "r2": {"stated_probability": 0.40, "reading": {}}}}
    rows = RB2.paired_rows(claims, labels, res)
    assert [r["id"] for r in rows] == ["r2"]
