# Claim benchmark: do published prediction-market numbers check out, and does `/v1/verify` catch the ones that don't?

Run 2026-12-16. Protocol: `docs/BENCHMARK_PROTOCOL.md`, written before any
sentence was labelled. Every change made after that is listed in its change
log with the reason, and each was made before the checker had run on the
data it affected. The checker was frozen (`benchmark/verifier_freeze.json`)
before the test set was run, and the test set was run once.

## Headline

| | Test set (84 sentences, 53 articles) | Dev set (36, 22 articles; used for tuning) |
|---|---|---|
| Published sentences that are wrong | **4 / 84 = 4.8%** (95% CI 1.1–9.8%) | 4 / 35 = 11.4% |
| Wrong sentences the checker flags (recall) | **3 / 4** (CI 0–100%: too few to measure) | 2 / 4 |
| Correct sentences it wrongly flags (false alarms) | **6 / 80 = 7.5%** (CI 2.4–13.9%) | 0 / 31 |
| Could not check | 0% | 0% |
| *Supplementary:* injected wrong numbers flagged | **45 / 46 = 97.8%** (CI 92.9–100%) | 28 / 28 |

CIs come from a bootstrap that resamples whole articles (5,000 draws).

**The pre-set bar (recall ≥ 70%, false alarms ≤ 20%) is technically met, but
the recall half rests on 4 real errors**, so it says almost nothing. The
supplementary set measures it properly. Real correct sentences got their
number moved 15 points, keeping only copies that the labels' own price
evidence shows are wrong. On those, **the checker catches 98% of wrong
numbers**, while wrongly flagging 7.5% of real correct sentences.

## What this says

1. **Published numbers are mostly right.** Two independent labelling passes
   by AI agents (Cohen's kappa 0.88; same market 97% of the time) found **8 errors in 119
   identifiable sentences (6.7%)**. Five were `stale`: the price had moved, but
   it had been at the stated number within the previous 72 hours. Two were
   `wrong_number` and one `wrong_contract` (one Fed bucket quoted as "a cut").
   No sentence named the wrong venue. This comes from sentences found by
   searching, so outlets that rank well in search are over-represented.
2. **When the checker is given the market, it reliably catches a wrong
   number** (98% of injected errors, 3 of 4 real ones).
3. **Its false flags come from reading the sentence, not from price data.**
   All 6 test false alarms, and the one injected miss, are parsing problems:

| id | What the sentence said | What the checker did |
|---|---|---|
| c002 | "a 66% chance of exactly **two** 2026 Fed hikes" | read "two hikes" as "a hike of any size"; flagged the contract (50 bp in total) |
| c003 | "**Back on November 1**, … were 65%" | took November as the contract's month (contract: by December 31) |
| c014 | "rose **32%** from 35% … to 67% by June 16" | checked 32% (the size of the rise) instead of 67%; also took June and March as contract months |
| c052 | "fell 10 pts in a day on Kalshi, **from 34%**" | checked 34%; the current value (24%) is only implied |
| c080 | "**Eighty-two percent** … with 12% for Eric Adams" | doesn't read spelled-out numbers, so checked 12% against the 82% market |
| c120 | "hovered around ~70% … pushing it back toward 75%" | checked the first number, not the one presented as current |
| c054i (injected) | "the 'Above **4.1%**' line trades with 36%…" | read the threshold 4.1% (an unemployment rate) as the probability |

   The one missed real error was c105 (`stale`: 77%, while the market was at
   about 73.5% at publication). This market's history is 12-hourly. The
   checker took the points either side of the publication time as 73–82%,
   which includes 77%. The labellers' two nearest points were 73.45% and
   73.55%. Coarse data cuts both ways.

4. **The hard part isn't tested here: finding the market.** The checker was
   *given* the right market for each sentence. The labelling agents needed
   several minutes per sentence to find it (search, venue choice, the right
   bucket, the right date). That is where an automated product would actually
   fail or succeed.

## What it means for the product

* As a **number checker**, it works when it knows the market: it catches
  wrong numbers about 98% of the time. False alarms (7.5%) come from parsing
  sentences, and a language model reading the sentence into (number, outcome,
  time) would likely remove most of them. That would be the next experiment,
  run on new sentences.
* As a **"catch the errors" product**, the demand case is weaker than the
  pitch assumed. Most published numbers are right, and the most common error
  is staleness, not misreading. The stronger offer may be a **time and source
  stamp**: "Polymarket, 77%, as of 14:00 ET; the market has since moved to
  71%." That is cheap to produce and true for every sentence, not just the 5%
  that are wrong.

## How it was built

1. **Collection.** Four collectors, split by topic (Fed and macro; US
   elections; other politics and world; crypto, tech and culture), recorded
   every qualifying sentence in the articles they opened (up to 3 per
   article), without checking prices. That gave 199 sentences from 101
   articles (`benchmark/raw/`).
2. **Selection.** One exclusion (a sentence explaining what a price means).
   Then 120 sentences sampled at random with seed 2026, from 75 articles,
   split by article into 36 dev and 84 test (`scripts/bench_assemble.py`).
3. **Labels.** Two passes, done by AI agents (Claude), not people. Each pass
   was split between two labelling agents who worked in separate folders, without the checker or each other's work. Each
   labeller found the market and its price at publication
   (`scripts/bench_tools.py`: Kalshi trades and hourly bid/ask; Polymarket
   price history). Agreement: 98.3% on the label (kappa 0.88). An adjudicator
   decided the 5 disagreements (`benchmark/adjudicated.jsonl`).
4. **Rules settled mid-way.** Labellers found sentences that quote an
   earlier price on purpose ("back on Nov 1", "from 70% to 18%"). These are
   now judged at the time they name, using the current number. The rule was
   written into the protocol before any checker run and applied to both
   passes. Without it, most "errors" would have been accurate historical
   quotes.
5. **Dev, then freeze.** Two dev runs led to general fixes, each with its own
   unit test: "from X to Y", bounds, "Prozent", "higher than 25 bps", month
   only versus a month the contract names, an old last trade as a caveat, and
   the "as of" price range defined as the protocol's tolerance. Then
   `scripts/run_benchmark.py freeze` recorded the code fingerprints, and the
   test set ran once.

## Limits

* Labels were made by AI agents under a written protocol, with two
  independent passes and an adjudicator, not by human experts. A human spot
  check of the 8 errors and the 7 checker mistakes is the obvious next step.
* With 4 real test errors, recall on real errors can't be measured. The
  injected set measures one error type (wrong number) only.
* Polymarket's history for older dates is often 12-hourly. Three labels rely
  on the points either side of publication; the checker's "as of" mode uses
  the same rule, so it agrees with the labels by construction on those three.
* In "as of" mode the price check uses the protocol's own definition of "the
  price then". That keeps the benchmark testing the reading of sentences and
  contracts, not a choice of tolerance. Live checks use bid/ask ±1 point.
* Sentences found by search, in English plus one German sentence: not a
  random sample of all coverage.

## Files

* `benchmark/claims.jsonl`: the 120 sentences (with split)
* `benchmark/labels*.jsonl`: both passes, adjudication, final labels
* `benchmark/verifier_*.jsonl`: checker output per sentence
* `reports/benchmark_dev.json`, `reports/benchmark_test.json`: all metrics,
  including by label, topic, sponsored and dated subgroups
