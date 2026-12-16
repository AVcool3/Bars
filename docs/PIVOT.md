# The pivot (2026-12-16)

## Decision

**Keep the research. Stop claiming the letter tells you which prices to trust.
Build verification: check any sentence about a prediction market before it is
published or acted on.**

```
POST /v1/verify
{"venue": "kalshi", "market_id": "KXFEDDECISION-27MAR-C25",
 "claim": "Markets imply a 58% chance the Fed cuts rates in March"}

-> needs_correction
   price           FAIL  Stated 58%; a cut of any size adds up to about 64%
                         across buckets (this 25 bp bucket alone: 58%)
   contract_terms  FAIL  The sentence covers a cut of any size, but this contract
                         pays only on exactly 25 bp. Adding the buckets
                         (25 bp 58%, 50 bp+ 6%) gives about 64%
   freshness       PASS  last trade 0.8 h ago
   suggested_text  "On Kalshi, traders price ... at about 58% (bid 57¢ / ask 59¢,
                    15:00 UTC, 16 Dec 2026). Adding Kalshi's buckets gives about
                    64% for a cut of any size."
```

Why this, and not the badge:

| | Reliability badge (old) | Claim verification (new) |
|---|---|---|
| Core claim | "This price is trustworthy" | "This sentence matches the contract, the live price and the time" |
| Can it be checked? | Only by waiting for outcomes; three tests did not support it | Immediately: each check is a fact (price, timestamp, rules text) |
| What it needs to be right | A forecasting edge on public data (efficient-markets problem) | Careful reading of contract terms and live quotes |
| Who pays | Unclear | Newsrooms, AI search/research agents, brokers: anyone who publishes odds |

## What the evidence says (our own studies)

| Study | Markets / pairs | Independent days | Result |
|---|---|---|---|
| Phase 0 (v0 liquidity grade) | 485 | 51 | Not supported (MDE 0.22) |
| 2024 election check | 237 | — | Not supported, wrong direction |
| 2025 extension, pooled (D7) | 1,892 | 316 | **Fail with power** (−0.018, CI −0.059 to +0.014, MDE 0.053) |
| Study 2 (XV1, cross-venue agreement) | 111 pairs | 39 | Inconclusive (+0.045, CI −0.095 to +0.139, MDE 0.16) |

**Correction (same day):** we earlier said the 90% next-day move intervals
"held up" (88–96% coverage in 2025). They did cover that often, but only
because they averaged 72–86 points wide: the model was trained on the price
at close (almost the outcome), not on a 24 h move. That is not a usable error
bar. The live API now returns no next-day range until a model with a true 24 h
target is fitted and tested.
Leads, not findings: when the venues disagree, the busier venue was more often
right (Study 2 H3, +0.030; after a post-hoc bootstrap fix, CI +0.001 to +0.049,
27 days; see `reports/xv_study2_erratum.json`).

## The outside review: what we checked and what we did

A full outside review (pasted into the session on 2026-12-16) found real
problems. Each was reproduced before being fixed.

| Review finding | Verified? | Action |
|---|---|---|
| Consensus weights A=1.0 … D=0.25 have no empirical support; the queried venue gets its grade weight while the matched venue gets 0.4, so the consensus depends on which venue you ask about | Yes (`bars/live.py` `GRADE_WEIGHT`) | Equal weights, order-independent; test added |
| API returns `consensus` as a number; React reads `consensus.price`, so the row never rendered | Yes | `consensus` is now an object |
| Disagreement shown as a weighted SD (7-pt gap → "3 pts") | Yes | Now the range (max − min) |
| Historical-frequency CI drawn as "price ± x" (price can sit outside its own interval) | Yes, by construction | Shown as a sentence about past markets, never as ± |
| 0–100% next-day interval for an A-grade 60% market | Yes. Root cause: the training target was the price at close, not a 24 h move (`bars/phase0.py` `price_next`), so tier A, which trades up to settlement, learned the jump to the outcome (q = 0.649) | Next-day range switched off in the live API until retrained |
| Incomplete trade history still got a letter | Yes | No tier without enough data |
| 50 bp decrease classified as 25 bp (`fed_outcome`) | Yes: it never read the number; it also coded "Hike 0bps" as a hike | Rewritten with 50 test cases; all 13 Study 2 Fed pairs re-derive unchanged |
| Crypto contracts "exact" without settlement metadata | Yes: `compare()` treated a missing field as equal | New level "unconfirmed" with the missing fields listed; different FOMC meetings no longer match |
| UI read `dollar_volume_7d`, API sends `dollar_volume` | Yes | Keys aligned |
| Wheel omits model files | Yes (38 files, no JSON) | `bars/paths.py` + `setup.py` ship models and Phase 0 results; checked by installing the wheel in a clean venv |
| H1's 10%-wide price bins can create a gap between perfectly calibrated groups | Yes, in principle (p(1−p) varies inside a bin) | Can't pre-register now (outcomes already joined). H1e, which adjusts for price continuously, gives a similar +0.051; both inconclusive. Future studies use continuous price adjustment |
| H3 bootstrap drops pairs when a day is drawn twice | Yes | Erratum computed (above); `bars/grade_xv.py` stays frozen |
| Agreement ≠ accuracy (shared error cancels in `|p_K − p_P|`) | Correct as mathematics | Agreement is shown as information, never as a trust score |
| Competitors | Partly: we could not confirm Octagon's "trust index" (it sells a Kalshi research agent) or the products named "pdata" and "Prediction.com". But cross-venue matching is crowded: CoinStats, PMXT, Prediction Hunt and Struct all match markets; Orrery and the Settlement Registry compare rules | Matching alone is not a moat; verification of *claims* is the product |
| Kalshi Developer Agreement may restrict commercial use of API data | Not yet read by us in full | See `docs/LICENSING.md`: resolve before any commercial launch |

## Next 30 days

1. **Benchmark: done 2026-12-16** (`reports/BENCHMARK.md`). 120 news
   sentences, labelled by AI agents in two independent passes. Only 6.7% were
   wrong, mostly stale. The frozen checker caught 98% of deliberately wrong
   numbers and wrongly flagged 7.5% of correct sentences; every mistake was a
   sentence-parsing problem. Not covered: AI-generated answers, and finding
   the market from the sentence.
   **Next:** (a) read sentences with a language model into (number, outcome,
   time) and re-test on *new* sentences; (b) a market-finding test (sentence
   only, no market id); (c) a human spot check of the labels; (d) try the
   "time and source stamp" framing with the customer conversations below.
2. **Licensing (week 1):** send the questions in `docs/LICENSING.md` to Kalshi
   and Polymarket.
3. **Ten customer conversations (week 1–3):** markets reporters, AI research
   tool builders, a brokerage content team. Show them the verify output on
   their own past articles.
4. **Research track (ongoing):** keep the prospective cross-venue test running
   on an always-on machine; replicate published liquidity-vs-calibration
   results at several time horizons with continuous price adjustment.
5. **Day 30:** decide commercial product vs research project.

Stopped until that decision: new venues, more simulation, frontend polish.
