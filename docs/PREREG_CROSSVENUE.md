# Study 2 pre-registration: a cross-venue agreement grade (XV1)

Written and pushed on 2026-12-14 (~19:35 UTC), **before any resolved cross-venue
history was matched, downloaded or analysed**. The commit that adds this file
is the timestamp of record. Anything changed later goes in "Deviations" at the
bottom, dated, with the reason.

The exact grade and every test statistic are frozen in code:
`bars/grade_xv.py`, sha256
`d782f7f70b47adc1c0c6881b29378e22c951f3eb167229f2c9dc4d071de4f1f4`
(also in `reports/grade_xv1_code.sha256`). The runner must refuse to run if
the file's fingerprint differs. `tests/test_grade_xv.py` (13 tests) checks it
on synthetic data.

## Why a new grade

The liquidity grade v0 failed three pre-registered tests (Phase 0, the 2024
election, and the 2025 extension D7). The last one had real power: the
smallest detectable effect was 0.053, and grade-D markets were, if anything,
slightly *more* accurate than grade-A. The overnight "grade v1" sketch
(quoted spread first) is shelved, because its lead reversed in 2025.

Cross-venue agreement is a different kind of signal. It does not ask "how
busy is this market?" but "do two separate crowds, with different users,
fees and rules, land on the same number?" It is also hard to fake: to make two
venues agree on a wrong price, a manipulator has to move both.

## What has been seen before this plan (stated honestly)

* **Live, unresolved** Kalshi–Polymarket pairs (the 2028 races and the
  Jan/Mar 2027 FOMC meetings), 14 snapshots: venues sit about 0.4 points
  apart on average. No outcomes exist for these.
* **Single-venue** Phase 0 and 2025 data, outcomes included. These were never
  paired across venues, and no disagreement number has ever been computed on
  them. Some of these markets will probably end up in the matched set.
* Public knowledge of major results (e.g. the 2024 US election). This is
  unavoidable, which is why inclusion below is rule-based (every matched
  outcome of every matched event), never hand-picked.

## The claim

For a question listed on both Kalshi and Polymarket, when the two prices
disagree 24 hours before the close, **the consensus price** (the two venues
pooled) turns out to be less accurate than when they agree, **at the same
displayed price**.

Why the consensus rather than each venue's own price: two prices 6 points
apart cannot both be within 3 points of the truth, so a per-venue test would
"pass" partly by arithmetic (`mechanical_floor` in the code measures that
built-in part). The consensus has no such built-in term. The per-venue version
is still reported, read against that floor.

## The grade (XV1)

* **Disagreement** `d` = |Kalshi price − Polymarket price| in probability
  points (for 3+ venues: highest minus lowest).
* **Letters:** quartiles of `d` across all eligible pairs: A ≤ 25th
  percentile < B ≤ median < C ≤ 75th percentile < D. A value exactly on a
  cut-off gets the better letter.
* **The cut-offs see only `d`, never outcomes** (`fit_cuts(d)` takes one
  argument; a test checks it). They are saved to `models/grade_xv1.json` and
  pushed **before outcomes are joined** (stage 3 below).
* The grade belongs to the question. Both venues' prices for one question get
  the same letter, so every letter has the same 50/50 venue mix.
* Questions on only one venue get no XV1 letter ("N").

## Data

* **Window:** anchor close between 2024-01-01 and 2026-12-13.
* **Scope:** politics/elections and Fed rate decisions listed on both venues
  (the user's priorities: politics first, macro second).
* **Snapshot:** anchor = the earlier of the two venues' *scheduled* close
  times; snapshot `s` = anchor − 24 h. Price = last trade strictly before `s`
  on each venue (`bars/features.price_at`), same as Phase 0.
* **Look-back:** trade counts and dollar volume over the 7 days before `s`
  (Phase 0's `LOOKBACK_DAYS`).
* **Eligibility (pair-level, both venues kept or both dropped):** neither
  venue stopped trading before `s` (the D6 rule); the *average* of the two
  prices is between 5% and 95%; each venue has at least 5 trades in the
  look-back.
* **Independence:** bootstrap clusters = UTC day of the anchor close (as in D6).
* **Data rights:** raw venue data stays in `data/` (git-ignored); only
  aggregate statistics and the match table (tickers, titles, rules notes) are
  committed.

### Four stages, each pushed before the next starts

1. **Matching (no prices, no trades, no outcomes).** A script lists candidate
   events from both venues using only titles, rules text and dates. A
   candidate is a match only if all of these hold:
   same underlying question (same race/office/meeting); same settlement
   criterion (e.g. not "popular vote" against "electoral college"); deadlines
   within 48 h of each other; outcomes map one-to-one, by normalised
   candidate name (`bars/sources/event_map.norm`) or by Fed outcome code.
   Anything ambiguous is excluded and the reason logged. Every outcome of a
   matched event is included. One reviewer pass, plus an independent second
   pass (separate agent) on all excluded events and a random 20% of included
   ones; disagreements are excluded. The table is committed as
   `bars/sources/resolved_matches.csv`.
2. **Census (still no prices or outcomes).** Count pairs, events and
   independent days; commit the counts as an addendum to this file. This says
   in advance how sensitive the test can be.
3. **Prices and cut-offs (no outcomes).** Download trades, build the pairs
   table **without** the outcome column (the builder drops any result field
   the venues return), apply the filters, compute `d`, fit and push
   `models/grade_xv1.json` together with the letter counts.
4. **Outcomes and evaluation, run once.** Join outcomes, run every test below,
   publish the report whatever it says.

## Tests

All CIs: 95% percentile bootstrap resampling whole days, 5,000 draws, seed 0.
Smallest detectable effect = 2.8 × bootstrap standard error (as in Phase 0).
Positive always means "works in the claimed direction". The functions named
are in `bars/grade_xv.py`.

| ID | Rows | Statistic | Role |
|---|---|---|---|
| **H1** | consensus, one per pair | `h1_primary`: price-matched Brier gap, D − A | **primary: decides the letter** |
| H6 | consensus | `h6_move`: price-matched gap D − A in the squared 12-hour move of the consensus | **decides the bar width** (separate decision, see below) |
| H1s | consensus | `h1s_spearman`: rank correlation of `d` with price-adjusted Brier (all pairs) | secondary |
| H1e | consensus | excess Brier gap D − A (`phase0.gap`, value `eb`) | secondary |
| H2 | consensus | `h2_beats_volume`: H1 minus the same gap for a volume-only grade | secondary |
| H1v | per venue, 50/50 | price-matched Brier gap D − A, reported with `mechanical_floor` and with (gap − floor) | secondary |
| H3 | per venue, pairs with `d` above the median | `more_liquid_gap`: Brier of the less-liquid venue minus the more-liquid one | secondary ("which bar to trust") |
| H5 | consensus | price-matched gap, `d` > 2 points vs ≤ 2 points (`AGREE_WITHIN`, the fee band) | secondary |

**Sensitivity checks (reported, cannot rescue a failed H1):** plain-average
consensus (`price_mean`) instead of the log-odds pool; only pairs where both
last trades are within 6 hours of `s`; dropping the single busiest day (e.g.
an election night); politics and macro separately.

## Decision rules, fixed now

* **H1 passes** (CI lower bound > 0): XV1 becomes the product's letter for
  questions on both venues, and the v0 letter is removed from the site.
* **H1 fails, smallest detectable effect ≤ 0.02:** the letter is dropped. The
  consensus and the gap are still shown, as plain information with no
  accuracy claim.
* **H1 fails, smallest detectable effect > 0.02:** inconclusive. The decision
  passes to the prospective test below; until then the site shows the gap
  without a letter.
* **H6 passes:** disagreement is added to the width of the error bars (a
  separate product decision, about bar width rather than the letter, so it
  gets its own single test).

**Honest expectation, before the census:** a few hundred matched pairs over
perhaps 60–150 independent days. On Phase 0 experience that gives H1 a
smallest detectable effect around 0.04–0.08, so **H1 will probably be
inconclusive**. Single yes/no outcomes are very noisy. H6 does not depend on
outcomes and should be several times more sensitive. The census in stage 2
will replace this guess with a number before any outcome is seen.

## Prospective test (the tie-breaker)

The cloud and home recorders (`scripts/record_cross_venue.py`) save both
venues' quotes every 15 minutes. For matched events whose 24-hour snapshot is
**after** this commit (starting with the Jan and Mar 2027 FOMC meetings, plus
rows added to `bars/sources/event_map.py` before their snapshot), the same H1
and H6 are computed using mid-quotes. Quotes sit closer together than last
trades, so the prospective letters use their own quartile cut-offs, fitted
outcome-blind on the prospective `d` values. The test is evaluated once, when
40 independent days have resolved or on 2027-12-31, whichever comes first,
and reported separately. This needs a recorder running on an always-on machine
(`scripts/autostart/`).

## Known limitations, stated in advance

* Only questions listed on both venues can be graded. That is a minority of
  all markets, though it includes most high-profile political and Fed
  questions.
* Arbitrage keeps liquid pairs close, so most of the variation in `d` may
  come from thin or stale markets. H2 checks whether XV1 adds anything beyond
  volume.
* Last-trade prices can be stale on one venue, which inflates `d`. The
  6-hour sensitivity check covers this.
* Matching can still be wrong where rules differ in ways neither rules text
  makes obvious. The second review pass and the excluded-events log are the
  safeguard.

## Stage 2 census (added 2026-12-16, before any price or outcome)

Counts only (`reports/xv_census.json`). Built from blind metadata; no prices,
volumes or outcomes of the matched pairs have been downloaded or looked at.

| Step | Count |
|---|---|
| Candidate pairs proposed (date + shared words/names) | 3,576 |
| Left after the outcome rule (X1) | 1,120 |
| Pass 1 matches | 169 |
| Upheld by pass 2 (all 169 re-reviewed, X3) | 137 |
| **Matched events in the final table** | **134** |
| **Outcome pairs** | **492** |
| **Independent days (approximate)** | **74** |

By pairing method: 76 events by candidate name, 55 single yes/no questions,
3 Fed meetings. By year: 5 in 2024, 81 in 2025, 48 in 2026. The busiest day
(31 Dec 2025, "by end of 2025" questions) holds 60 outcome pairs. The table
is `bars/sources/resolved_matches.csv` (events) and
`bars/sources/resolved_outcome_pairs.csv` (outcome pairs).

**What this says about power, before any outcome is seen.** Stage 3's
eligibility rules (both venues traded, price undecided) will remove some
pairs, so the final test will have at most about 74 independent days. The
2025 extension (D7) reached a smallest detectable effect of 0.053 with 316
days. Scaling by √days, about 74 days suggests roughly 0.1 for H1. That is
far above the 0.02 line in the decision rules, so **H1 is expected to be
inconclusive**, and the letter decision will pass to the prospective test.
H6 (the 12-hour move) does not depend on single outcomes and remains the
retrospective test with a real chance of a clear answer.

**Why few 2024 events matched (5), checked 2026-12-16:** Kalshi's 2024
election contracts settle at certification or inauguration, weeks after
election day (the presidential market's expiry is 21 Jan 2025). Polymarket's
versions resolve on the result. Rules 2 and 3 (same settlement criterion;
resolution within 48 hours) exclude these pairs whatever the candidate
generator does, so this is the rulebook working as written, not a recall
bug. Nothing was changed.

## Deviations

All of these happened in stage 1 (matching), **before any price, trade or
outcome of a matched pair was downloaded or looked at**. None can move the
results in a chosen direction. They only change which contracts count as
the same question, and every change makes that stricter.

* **X1 (2026-12-16): outcome rule applied by code first.** Rules 4 and 5
  (one-to-one Yes/No outcome pairs) were checked by code
  (`scripts/xv_stage1.py prefilter`) before human-style review. 2,456 of the
  3,576 proposed candidates could not produce a single outcome pair and were
  excluded without review; 1,120 went to review. This applies a written
  rule; it adds none.
* **X2 (2026-12-16): second review pass re-run.** The first attempt at pass 2
  ran while pass 1 reviewers' working scripts, which listed their match
  decisions, were still in the shared scratch folder. No pass 2 reviewer
  reported reading them, but independence could not be shown. Those
  scratch files and the first attempt's decisions were set aside
  (git-ignored `data/xv/review/quarantine/`). Pass 2 was re-run with each
  reviewer confined to its own folder and its own input file, and each
  confirmed it read nothing else. The two attempts agreed on 441 of 454
  candidates. Only the re-run is used.
* **X3 (2026-12-16): second pass extended to every pass 1 match.** The plan
  sampled 20% of pass 1's matches. Pass 2 upheld 29 of those 34 (85%), which
  suggests about one unreviewed match in seven could be wrong. A wrong match
  shows up as a fake disagreement, which is exactly what this grade measures.
  So the remaining 135 pass 1 matches also went through pass 2, with the
  same rule: any disagreement excludes the pair.
* **X4 (2026-12-16): Fed "25+" bucket not paired.** A reviewer noticed that
  Polymarket's "25+ bps increase" covers both Kalshi's 25 bp and larger hike
  buckets, while the outcome code mapped it to "25 bp". `fed_outcome` now
  returns no code for "25+" labels, so that bucket is never paired (rule 4).
  `bars/grade_xv.py` is unchanged, and its fingerprint still matches.
* **X5 (2026-12-16): which outcome counts, fixed before any outcome is
  downloaded.** The plan did not say what happens when the two venues settle
  a matched question differently. Fixed now, in stage 3, before stage 4
  fetches any result:
  * `y` is used only when **both** venues report a clean Yes/No result and the
    two results **agree**. The pair is then scored once with that `y`.
  * A pair where the venues **settled differently**, or where either venue
    has no clean Yes/No result (voided, 50/50, unresolved), is left out of
    every test. Their number is reported. Settled-differently pairs are listed
    by ticker in the report, because two venues settling the "same" question
    differently is itself evidence about how hard matching is.
  * Stage 4 refuses to run if `bars/grade_xv.py` no longer matches its
    fingerprint or if `models/grade_xv1.json` differs from the committed copy.
* **X6 (2026-12-16): how the secondary statistics are computed.** Written
  down now so the stage 4 code has no free choices left:
  * **MDE** (smallest detectable effect) = 2.8 × the standard deviation of
    the bootstrap draws, as in Phase 0.
  * **H1v**: `price_matched_gap` (Brier, D − A) within each venue, averaged
    50/50; also bootstrapped as (gap − `mechanical_floor`).
  * **H1e**: plain mean `eb` of D minus mean `eb` of A on consensus rows (one
    venue, so no weights).
  * **H5**: `price_matched_gap` on consensus rows, group "D" = `d` > 2 points,
    group "A" = `d` ≤ 2 points.
  * **H3**: per-venue rows of pairs whose `d` is strictly above the median
    `d` of eligible pairs.
  * **Topic split**: macro = pairs matched by Fed code (`pair_by` = fed),
    politics = everything else.
  * **Sensitivities** are reported for H1 and H6. The plain-average check
    recomputes both the snapshot and the 12-hour price as plain averages.
* **X7 (2026-12-16): rounding fix and a mismatch sensitivity check, from
  looking at prices only, before any outcome.** Building the stage 3 table
  showed two things. Both changes were made and pushed before stage 4
  downloaded any result.
  1. *Floating-point ties.* Many pairs disagree by exactly 1 point, and the
     first quartile cut-off is 1 point. Floating point stored some of those
     1-point gaps just above 0.01 and some exactly on it, so identical gaps got
     different letters (the first build split the pairs 28/28/28/28). `fit_cuts` and
     `assign` now round to 6 decimals before comparing. A test was added. The
     grade's fingerprint in `reports/grade_xv1_code.sha256` was updated to the
     new code; the old one is in git history.
  2. *Possible mismatches.* A few eligible pairs differ by 30–65 points
     (e.g. a Georgia primary at 91% on Kalshi and 26% on Polymarket). That
     looks more like two different questions than a real disagreement. The
     match table was decided blind and is **not** edited on the basis of
     prices. Instead a sensitivity check is added: H1 and H6 without pairs
     that differ by more than 20 points. Like the other checks, it cannot
     rescue a failed H1. Rule X5 also removes a mismatched pair whose two
     questions settled differently.
* **X8 (2026-12-16): H6 seen early in the code dry run.** Before the real
  run, stage 4's code was dry-run on random fake outcomes in a scratch
  folder, to catch bugs. H6 uses only prices, not outcomes, so that dry run
  showed its real value (about +0.005, rough 300-draw CI −0.0006 to +0.012).
  Every change in X7, the cut-offs and the runner code were fixed before the
  dry run. Nothing that affects H6 was changed after it. The official H6
  figure is the one from the single stage 4 run with 5,000 draws.
* **X9 (2026-12-16): stage 4 fetch bug, run repeated.** The first stage 4
  run fetched Polymarket results without `closed=true`. Polymarket's API then
  returns nothing for settled markets, so 0 of 492 Polymarket results came back
  and, under rule X5, **zero pairs were scored**: every test came out empty.
  No outcome-based number was produced or looked at. The query was fixed
  (the same one stage 3 used), the empty report was deleted, and stage 4 was
  run again. That second run is the official one.
