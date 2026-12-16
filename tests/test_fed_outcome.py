"""Table-driven tests for bars.sources.event_map.fed_outcome.

fed_outcome turns one Fed-meeting outcome label into a short code so a Kalshi
contract and a Polymarket contract on the same meeting can be paired:

    H0            hold (no change)
    C25 / H25     cut / hike of exactly 25 bp
    C50 / H50     cut / hike of exactly 50 bp (and so on, in 25 bp steps)
    C26 / H26     cut / hike of MORE than 25 bp  (= "50+", ">25bps")
    C51 / H51     cut / hike of MORE than 50 bp  (= "75+", ">50bps")
    ""            not a single-meeting rate bucket, or ambiguous: never paired

Two labels pair only if they get the same non-empty code, so a wrong code
pairs two different questions. The outside review found "50 bps decrease"
coded as C25 (the size was never read, only "50+"/">25" were special-cased).

The label phrasings below are copied from the venues' real data:
* Kalshi tickers end in C25/C26/H0/H25/H26 and the yes_sub_title reads
  "Cut 25bps", "Cut >25bps", "Fed maintains rate", "Hike 0bps", "No change",
  "No cut/hike", "Hike 25bps", "Hike >25bps".
* Polymarket groupItemTitle reads "25 bps decrease", "50 bps decrease",
  "50+ bps decrease", "75+ bps decrease", "No change", "No Change",
  "25 bps increase", "25+ bps increase", "50+ bps increase", and on combo
  markets "25bp cut, Dissents: ≤2" or "Cut–Pause–Cut".
"""

import pytest

from bars.sources.event_map import fed_outcome

CASES = [
    # --- Kalshi ticker suffixes (already codes) ---------------------------
    ("C25", "C25"), ("C26", "C26"), ("H0", "H0"), ("H25", "H25"), ("H26", "H26"),
    ("c25", "C25"),
    # --- Kalshi yes_sub_title ---------------------------------------------
    ("Cut 25bps", "C25"), ("Cut >25bps", "C26"),
    ("Hike 25bps", "H25"), ("Hike >25bps", "H26"),
    ("Fed maintains rate", "H0"), ("No change", "H0"),
    ("Hike 0bps", "H0"),            # Kalshi's old H0 subtitle: a 0 bp hike is a hold
    ("No cut/hike", "H0"),          # mentions both directions, but negated: a hold
    # --- Polymarket groupItemTitle: cuts -----------------------------------
    ("25 bps decrease", "C25"),
    ("50 bps decrease", "C50"),     # the reported bug: was C25
    ("75 bps decrease", "C75"),
    ("50+ bps decrease", "C26"),    # 50 or more == more than 25 (25 bp steps)
    ("75+ bps decrease", "C51"),    # 75 or more == more than 50; was C25
    ("25+ bps decrease", ""),       # 25 or more == any cut: spans C25 and C26
    # --- Polymarket groupItemTitle: hikes ----------------------------------
    ("25 bps increase", "H25"),
    ("50 bps increase", "H50"),
    ("75 bps increase", "H75"),
    ("50+ bps increase", "H26"),
    ("75+ bps increase", "H51"),
    ("25+ bps increase", ""),       # found in the Study 2 review: spans H25 and H26
    # --- Polymarket groupItemTitle: holds ----------------------------------
    ("No Change", "H0"),
    # --- other natural phrasings ---------------------------------------------
    ("Cut 50bps", "C50"), ("Hike 75 bps", "H75"), ("cut by more than 25 bps", "C26"),
    ("Decrease of at least 50 bps", "C26"), ("Cut 50 basis points", "C50"),
    ("Hike rates by >50bps", "H51"),
    # --- must NOT get a code -------------------------------------------------
    ("Cut", ""), ("Hike", ""),                       # no size
    ("25bp cut, Dissents: ≤2", ""),                   # extra condition (dissents)
    ("No change, Dissents: >2", ""),
    ("Cut–Pause–Cut", ""), ("Cut–Cut–Cut", ""),       # three meetings, not one
    ("Pause–Pause–Pause", ""),
    ("0", ""), ("4+", ""),                            # "how many cuts this year" buckets
    ("Cut 0.25%", ""),                                # percent units: not parsed, so refused
    ("Cut 30bps", ""),                                # not a 25 bp step
    ("Cut 25bps and hike 25bps", ""),
    ("", ""), (None, ""), ("banana", ""),
]


@pytest.mark.parametrize("label,code", CASES)
def test_fed_outcome_table(label, code):
    assert fed_outcome(label) == code


def test_exact_and_open_buckets_never_share_a_code():
    """'50 bps decrease' (exactly 50) and '50+ bps decrease' (50 or more) are
    different questions whenever a venue also lists 75+; they must not pair."""
    assert fed_outcome("50 bps decrease") != fed_outcome("50+ bps decrease")
    assert fed_outcome("75 bps increase") != fed_outcome("75+ bps increase")


def test_kalshi_and_polymarket_phrasings_agree():
    """Each Kalshi bucket and its Polymarket twin get the same code."""
    twins = [("C25", "25 bps decrease"), ("C26", "50+ bps decrease"), ("H0", "No change"),
             ("H25", "25 bps increase"), ("H26", "50+ bps increase"),
             ("Cut >25bps", "50+ bps decrease"), ("Hike 0bps", "No Change")]
    for k, p in twins:
        assert fed_outcome(k) == fed_outcome(p) != ""
