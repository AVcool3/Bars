# Claim benchmark 2: protocol for the language-model sentence reader

**Written 2026-12-16, before any sentence for this benchmark was collected,
labelled, or read by either reader.** Changes after this point are logged at
the bottom with a date and whether anything had been seen.

## 0. Why a second benchmark

Benchmark 1 (`docs/BENCHMARK_PROTOCOL.md`, `reports/BENCHMARK.md`) found that
every one of the checker's mistakes on its test set came from **reading the
sentence** (spelled-out numbers, "from X to Y", an implied number, a count of
Fed hikes read as one decision, a date read as the event month, a threshold
read as the probability). The fix, `bars/claim_reader.py`, asks a language
model (Claude Opus 5.5, structured output) to read the sentence into fixed
fields, which `verify()` then uses instead of the regular expressions.

That fix was designed **after** seeing benchmark 1's test results, so
benchmark 1 can no longer test it fairly. Running it there is reported only as
a clearly labelled **post-hoc** check. The honest test is on **new sentences**
from articles benchmark 1 never used.

**Questions:**
1. **Reading (primary):** how often does each reader get the sentence's number
   right? Compared on the same sentences: the rules reader (the frozen
   benchmark-1 behaviour) vs the model reader.
2. **End to end (secondary):** with each reader, how many wrong sentences does
   the checker catch (recall) and how many correct ones does it flag (false
   alarms)? Plus recall on injected wrong numbers, as in benchmark 1.

## 1. Sentences

Same inclusion rules as benchmark 1 §1 and its change log (named outlet,
published 2025-01-01 to 2026-12-16, a specific probability attributed to
Kalshi, Polymarket or "prediction markets" meaning them; not venue-owned
pages; explanatory example prices excluded; headlines and deks included;
sponsored pages included and flagged), plus:

* **New articles only:** no URL in `benchmark2/exclude_urls.txt` (the 101
  articles benchmark 1's collectors opened), and no syndicated copy of one.
* **No hunting for hard sentences.** Collectors record **every** qualifying
  sentence in each article they open (up to 3 per article), easy or hard,
  without judging how it reads or checking prices. Seeking out awkward
  wording would bias the test toward the model reader.
* Four collectors split by topic as before (macro; US election races; other
  politics and world; crypto, tech, culture and sport), told the same.
* **Selection:** drop exact duplicates, sentences failing the rules, and
  sentences already in benchmark 1. Keep at most 3 per article; if more than
  120 remain, sample 120 at random with **seed 2027**.

## 2. Split

Articles, not sentences, split at random with **seed 2027**: 30% dev, 70% test.

* **Dev** may be used to change the reader (its prompt, schema, or how
  `verify()` uses the reading). Every change is logged below.
* Then these files are frozen by sha256: `bars/claim_reader.py`,
  `bars/verify.py`, `bars/history.py`, `bars/api/verify_fetchers.py`.
  The test set is run **once** with each reader. The model's readings for
  test are stored (`benchmark2/reader_cache.jsonl`) and committed, so the
  scores can be recomputed without calling the model again.
* Model settings are fixed in `bars/claim_reader.py` (model, effort, prompt
  version). If the API's fallback model answers instead (a refusal), that is
  recorded per sentence and reported.

## 3. Labels (made without seeing either reader's output)

As benchmark 1 §3 and its change log, with the same labeller brief
(`benchmark/LABELLER_BRIEF.md`, copied to `benchmark2/LABELLER_BRIEF.md`
with only paths changed), two independent passes and an adjudicator. In
particular, **`stated_probability`** is the probability the sentence gives
for the labelled market at the latest moment it describes ("from 35% to
67%" → 0.67; "fell 10 points from 34%" → 0.24; "Eighty-two percent" → 0.82),
or null if it gives none. Labellers also record **`stated_bound`**: "exact",
"at_least" or "at_most".

Labellers must not run `bars/claim_reader.py` or anything that calls a
model reader or the verifier.

## 4. Measures

**Reading accuracy (primary).** For each identifiable sentence, a reader is
right if its number equals the adjudicated `stated_probability` within 0.5
points (both null also counts as right) **and** its bound equals
`stated_bound`. Reported for each reader on test, and the paired difference
(model − rules) with a 95% CI by bootstrap over articles (5,000 draws, seed 0).

**End to end (secondary), per reader, on test:** error rate in published
sentences, recall (flagged errors ÷ errors), false-alarm rate (flagged
`correct` ÷ `correct`), `cannot_verify` rate, and recall on injected wrong
numbers (built by `scripts/bench_perturb.py` from labels only, same rules as
benchmark 1). Flagged = `needs_correction`.

**Bar, set now.** The model reader is adopted as the default reader if, on
test:
1. its reading accuracy is higher than the rules reader's, with the 95% CI of
   the difference above 0; **and**
2. its false-alarm rate is ≤ 0.10; **and**
3. its injected-error recall is ≥ 0.90 and not lower than the rules reader's
   by more than 5 points.

Otherwise the result is reported as it is, with every misreading listed, and
the rules reader stays the default.

**Also reported:** each reader's mistakes, one by one; cost and time per
sentence for the model reader; the post-hoc rerun of benchmark 1 (dev, test
and injected), labelled post-hoc everywhere it appears.

## 5. Known limits (stated in advance)

* The labellers are AI agents too (as in benchmark 1). If they and the model
  reader share a blind spot, reading accuracy is overstated. A human spot check
  of the labels is recommended and will be reported if done.
* The checker is still **given** the correct market; finding the market from
  free text is not tested.
* The model reader needs an API key and a network call per sentence (cached).
  Without a key, `read_claim` falls back to the rules reader; the benchmark
  runs in strict mode, so a missing key stops the run instead of silently
  mixing readers.
* About 120 sentences with an error rate near 5% again leaves few real errors.
  Recall on real errors will be imprecise; the primary measure (reading
  accuracy) uses every sentence and does not have that problem.

## Change log

* **2026-12-16, after collection, before selection, labelling or any reader
  run** (edge cases the four collectors raised; decided on the wording of the
  sentences and pages only, never on prices):
  - **Excluded:** sentences whose page shows no publication date (3, Newsweek:
    no time to check the price at); and a sentence whose latest value is a
    word, not a number ("went from 2-1 odds ... to a tossup").
  - **Included:** sentences that explain how contracts work **using the
    market's actual price** ("For example, the Seahawks have a 68% chance",
    "84 cents gets you a dollar", "That percentage corresponds to a 63-cent
    price"). Benchmark 1 excluded only made-up example prices; these report a
    real one. Also included: trading advice or opinion that states the price
    ("At 81¢, ... may be overpriced"), an author's inference about a venue's
    price, "60% of Kalshi users backing her", bullet/list items, subheads,
    captions and label lines (published text, as headlines are), newsletters
    on Substack/Buttondown (named author and publication), and a page that
    says it was written by an automated newsroom (it is published text).
  - **Ranges and vague approximations** ("~54–65%", "mid-50s", "between 1%
    and 2%"): kept for the end-to-end measures. Labellers record
    `stated_range: [low, high]` (fractions; "mid-50s" = [0.53, 0.57]) and
    `stated_probability` = the midpoint. These sentences are **left out of
    reading accuracy** (§4), because one number is not "the" reading of a
    range. Fractions in words ("around half", "one-quarter", "more than
    three-quarters") are numbers, not ranges (0.50, 0.25, at_least 0.75).
  - **Updated pages:** when a page prints an update time and the text was
    updated, the reference time is the printed update time (the numbers are as
    of then), as benchmark 1 used the page's printed date. Collectors' notes
    say which pages these are.
  - Venue named only in the headline, a neighbouring sentence, or an
    affiliate/promo paragraph: included, as in benchmark 1; sponsored and
    affiliate pages are flagged and reported separately.

**2026-12-16, after labelling, before any reader run on benchmark 2.**
Two blind passes agreed on 110 of 120 primary labels (0.958, kappa 0.81) and
on 98% of the stated numbers. An adjudicator who could not see either reader
decided the other 10 (`benchmark2/labels_adjudicated.jsonl`; sided with pass A
6 times, pass B 3 times, and its own reading once). Final labels: 106 correct,
9 stale, 3 wrong_number, 2 unidentifiable (dev 31/6/1/0, test 75/3/2/2).
The adjudicator flagged five places where the rules were unclear. They are
recorded here as decided, and none is changed after any reader output exists:
  - "approaching / nearly / almost N%" is read as **exact N** (n022), the same
    as "nearly 32%" in n085. The other readings would change n022's label.
  - When a vague range ("mid-50s") comes before a specific number, the range
    is the first probability, so the sentence leaves reading accuracy (n019).
  - Sparse history: the "points either side" rule applies only when no point
    falls in the 6 h window. n076 is labelled wrong_number on one point 3.8 h
    before publication, at low confidence; a fast move followed. This is
    reported as a likely label error, not changed.
  - A date with no time is written as a plain date and treated as noon ET,
    date-only (n022, n102).
  - "Closest venue to the stated number" compares each venue's last trade at
    publication; for these sentences it changed no label.

**2026-12-16, scorer fix, before any language-model reader run.** The scoring
script did not yet drop range sentences from reading accuracy, as §1 says it
must. It now does (`paired_rows`, with a test). Only the rules reader's dev
output existed at the time. On dev, with ranges dropped, the rules reader read
33 of 38 sentences right (n045, n055, n060, n061, n100 wrong).
