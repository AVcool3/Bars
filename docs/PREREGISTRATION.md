# Phase 0 pre-registration: does the grade predict how wrong a price will be?

Written **before** any market data was downloaded (first commit of this file is
the timestamp of record). Anything changed after results were seen is listed
in the "Deviations" section at the bottom, with the reason.

## The claim being tested

A prediction-market price shown as "62%" is more trustworthy in some markets
than others. If a liquidity/integrity **grade** (A = most trustworthy, D = least)
is worth anything, then **markets graded D should end up further from the
truth than markets graded A, after allowing for the fact that prices near 50%
always have bigger squared errors.**

## Data

| | Kalshi | Polymarket |
|---|---|---|
| Markets | Settled yes/no markets (`result` ∈ {yes, no}); multivariate combo series (`KXMVE*`) excluded | Closed binary markets whose final `outcomePrices` are exactly ["1","0"] or ["0","1"] |
| Window | Close time 2026-04-01 → 2026-12-10 (UTC) | Same |
| Sampling | Per category, a spread of series (not only the biggest), then a **seeded random** sample of markets in each series with ≥ 50 contracts traded, so thin markets are included on purpose | Seeded random sample across volume bands ($1k–10k, 10k–100k, 100k–1M, >1M) |
| Data used | Public trades; hourly candles (YES bid/ask) | Public v2 trades (wallet of the taker side only) |

Raw data stays on the local machine (git-ignored); only aggregate statistics are
committed. See `docs/DATA_POLICY.md`.

## Snapshot and price (no look-ahead)

* **Snapshot time** `s = close − 24 h`, where close is Kalshi `close_time` or
  Polymarket `closedTime` (the time trading actually stopped).
* **Price** `p` = last trade price (YES terms) strictly before `s`.
* **Outcome** `y` ∈ {0, 1} from settlement.
* Every feature uses only trades/candles with timestamp **< s**. This is
  enforced by one function (`bars.features.snapshot_features`) and by a
  "time-travel" test that adds fake future trades and checks no feature moves.
* **Primary analysis keeps only 0.05 ≤ p ≤ 0.95** (markets already decided at
  the snapshot add nothing) and markets with ≥ 5 trades in the 7 days before `s`.
* Secondary horizons (reported, not used for the decision): 6 h and 72 h.

## Features (7-day lookback before s)

1. log dollar volume  2. log trade count  3. staleness (log hours since last
trade)  4. Amihud illiquidity (|Δ logit price| per dollar, hourly)  5. Roll
implied spread  6. quoted spread at s (Kalshi only, from candles)  7. hourly
volatility  8. share of volume in thin hours (00–12 UTC) and at weekends
9. concentration: Polymarket top-5 wallet share of volume; Kalshi trade-size
Herfindahl  10. Polymarket round-trip ("wash-like") volume share
11. |p − 0.5| and category (controls, not part of the grade).

## The grades

* **Grade v0 (fixed rule, chosen now, never tuned):** liquidity score =
  average of within-venue z-scores (z-scoring uses training-set statistics) of
  +log dollar volume, +log trade count, −staleness, −log Amihud, −Roll spread,
  −quoted spread (Kalshi), −concentration. Grade = training-set quartile of the
  score: A (top 25%) … D (bottom 25%).
* **Volume-only baseline** (what a simple "liquidity checker" would do):
  quartiles of log dollar volume.
* **Grade v1 (fitted, exploratory):** gradient-boosted model of squared error
  on all features + p(1−p), trained on the training period only.
* **Random control:** grade v0 labels shuffled within venue (1,000 times).

## Train / test split

By close time, per venue: earliest 70% of markets = training (sets z-score
statistics, quartile cut points, v1 model, conformal calibration), latest 30%
= **test** (all reported numbers).

## Outcome measures

* **Excess Brier** for a market: `EB = (p − y)² − p(1 − p)`. Its expectation
  is 0 for a perfectly calibrated price at any p, so it removes the
  "near-50% markets always look worse" effect. Positive = worse than
  calibrated.
* Secondary: raw Brier; calibration slope (logistic regression of y on
  logit p; 1 = calibrated, < 1 = overconfident); Murphy reliability term.

## Hypotheses and decision rules (test set)

* **H1 (primary):** mean EB(grade D) − mean EB(grade A) > 0 for grade v0.
  Passes if the 95% **cluster-bootstrap** CI (resampling events, 5,000 draws)
  lies entirely above 0. Venues pooled; each venue also reported.
* **H2:** grade v0's D−A gap is larger than the volume-only baseline's
  (bootstrap CI of the difference above 0). Secondary: may be underpowered.
* **H3:** the observed D−A gap exceeds the 95th percentile of 1,000 shuffled
  grade assignments.
* **H4 (intervals):** a 90% Mondrian split-conformal interval for the price
  move from s to s + 24 h, calibrated per grade on training data, covers
  between 87% and 93% of test markets in every grade, and is wider for D
  than for A.

**If H1 fails, the report says so plainly**, and the next step is to find out
which features carry signal before building more product.

## Known limitations, stated in advance

* Last trade price is not the same as the displayed mid; Kalshi mid is
  reported as a robustness check.
* Markets within one event (e.g. many brackets of one Fed meeting) are
  correlated; that is why the bootstrap resamples events, not markets.
* Polymarket trade rows include only the taker's wallet, so the wash-trading
  measure is a heuristic, not the Columbia network method.
* One season of data; categories differ by venue.

## Deviations

**D1 — 2026-12-14 ~04:38 UTC, before any full download had finished or any
result was computed. Topic priority (user direction).**
* Sampling now favours **politics/elections** (first) and **economic/macro**
  (second). Kalshi: Politics + Elections + Economics + Financials get up to 20
  series × 30 markets each; other categories 3 × 10. Polymarket: tag groups
  politics (tags 2, 144, 102289) and macro (100328, 159, 702, 100201, 370),
  400 markets per volume band each; an untagged "other" group, 120 per band.
* **H1–H4 are now evaluated on the politics + macro markets** (the "focus"
  set). The "other" group is reported separately as a comparison, not used for
  the pass/fail decision.
* **Added: a second out-of-sample check on the 2024 US election.** The grade
  frozen from the 2026 training period is applied, unchanged, to the largest
  2024 election contracts on both venues (presidential, swing states, Senate).
  Reported as a secondary result and as case studies.
* Polymarket listing is capped at 1,500 markets per tag and volume band
  (Gamma's paging), sampled at random from what was listed.

**D2 — 2026-12-14 ~04:46 UTC, found on synthetic data before any real result.
Excess Brier has a blind spot.** Its expectation is (p − q)(2p − 1) for a
price p and true probability q: positive when a price is too extreme,
negative when it is too timid. Noisy prices still score worse on average
(≈ 2·Var(noise)), so H1 stays exactly as registered, but two robustness
measures are now reported next to it, with the same bootstrap:
* **H1b, price-matched Brier gap**: mean Brier(D) − mean Brier(A) within the
  same 10%-wide price bins, averaged over bins (`price_matched_gap`).
* **H1c, calibration-slope gap**: slope(A) − slope(D) from the logistic
  calibration fit; noise in prices pulls the slope below 1.
Both were checked on synthetic markets (tests/test_grade_synthetic.py) before
being run on real data.

**D3 — 2026-12-14 ~04:48 UTC, before results. More Kalshi politics.** The
main Kalshi sampler found only 102 politics/election markets, because the
largest Kalshi politics series are long-dated. A supplementary sample scans
up to 600 Politics + Elections series and draws up to 30 markets from each
(`scripts/sample_kalshi_politics.py`, seed 11). Both samples are analysed together.
*Correction (D6): the review found the real cause of the shortfall was a
sampler bug (each category after the first was capped at 3 series), not
long-dated series. The bug is fixed for future samples; the drawn sample is
kept as is, so the Kalshi politics set comes mostly from the supplementary sampler.*

*Timestamp note: D1–D3 originally carried estimated clock times; they were corrected
to the matching commit times at 05:25 UTC. Their order relative to the data
and results is unchanged.*

**D4 — 2026-12-14 ~05:20 UTC, before any real-data result. 2024 election check
uses Polymarket only.** Kalshi's 2024 election contracts are few and very
large, so the frozen-grade check runs on a seeded sample of 529 resolved
Polymarket politics markets that stopped trading 2024-10-01 to 2024-12-15
(`scripts/download_election2024.py`, seed 2024), not on hand-picked headline contracts.

**D5 — 2026-12-14 ~05:30 UTC, before any real-data result. Exploratory
manipulation flags.** The attack simulation showed that GradeV0 rewards
activity, so wash trading can *raise* a grade. GradeV0 is **unchanged** and
H1–H4 are unaffected. Three warning signals (`bars/flags.py`: final-hour
volume share, last trade vs 24 h VWAP, fresh-wallet share) are computed,
thresholded at each venue's training 95th percentile, and reported as an
**exploratory** result (price-matched Brier gap, flagged − clean). They are
labelled exploratory everywhere because they were designed after registration.

**Reporting addition (no decision rule changed).** Every hypothesis also reports
a minimum detectable effect (≈ 2.8 × bootstrap standard error), so a failed
test can be read as "no effect" vs "not enough data".

**D6 — 2026-12-14 ~05:45 UTC, after an independent code review and BEFORE any
grade-vs-accuracy result was computed on real data.** The reviewer (a separate
agent, told not to compute results) found defects that would bias the test.
Changes:
1. **Snapshot anchored to the scheduled close.** s = scheduled close − 24 h.
   Kalshi: `expected_expiration_time` for markets that may close early,
   otherwise `close_time`; Polymarket: `endDate`. Markets that had stopped
   trading before s are dropped. Reason: a market's own close moves earlier
   when the event happens, so the old rule selected on the outcome (on
   synthetic, perfectly calibrated "by date" markets it produced excess Brier
   up to +0.6 instead of 0).
2. **Polymarket close** = `endDate` (scheduled) and `closedTime` (actual),
   replacing min(closedTime, endDate), which did not match this document.
3. **D − A is computed within each venue** and averaged with weights equal to
   each venue's share of the focus test set (fixed before resampling). Pooled
   D − A mixed a venue-level offset into the "grade effect".
4. **Clusters = calendar day of the scheduled close (UTC), across venues**,
   instead of events: markets resolving the same day share shocks (e.g. one
   polling miss on election night). Sensitivity: results without the US
   election nights; results on markets that did not close early.
5. **H3 permutation shuffles grades within (venue, day) blocks** (the
   venue-wide shuffle rejected ~7% of true nulls at 5% in simulation).
6. **Kalshi dollar volume = cash the taker paid** (price for YES buys,
   1 − price for NO buys), not YES-price × contracts, which partly encoded the
   price into the grade.
7. **Train/test split by a time cut-off per venue**, so markets closing at the
   same instant stay on one side.
8. H4 reports 95% CIs on coverage; the 87–93% rule is unchanged but is likely
   to fail by chance at ~100 markets per grade.
9. Minor: one-sided Kalshi books give no quoted spread; failed Polymarket
   requests mark a market incomplete.
**D6 addendum (same session, still before any result).** Kalshi's
`expected_expiration_time` is often weeks after trading stops (certification
dates), which would have dropped nearly all election markets. Refined rule:
when every sampled market of a Kalshi event stopped trading within 5 minutes
of each other, the close is outcome-symmetric and the actual close is used;
otherwise the scheduled close is used as above. Polymarket keeps `endDate`.

Known and not fixed: the Polymarket $1k lifetime-volume sampling floor admits
~3.5% of eligible markets only because of post-snapshot trading (small
positive bias in D − A); stated here as a limitation.

**D7 — 2026-12-14 ~17:36 UTC, written and pushed BEFORE any 2025 data was
downloaded. History extension: the frozen grade on Jan 2025 – Mar 2026.**
(User direction: frozen grade, this window, politics + macro only.)

*Why.* Phase 0 failed with a smallest detectable effect of 0.22 because the
focus test set covered only 51 independent days. More markets on the same days
do not help; more days do. This adds about 15 months of earlier closes.

*Data.* Markets that closed 2025-01-01 → 2026-04-01 (UTC), politics + macro only,
in their own folder (`data/ext2025/`, git-ignored), with new seeds:
* Kalshi: the Phase 0 sampler restricted to Politics, Elections, Economics,
  Financials (`--focus-only`; same budget, 20 series × 30 markets), seed 2025;
  plus the D3 politics sampler (up to 600 series, ≤ 30 markets each), seed 2025.
* Polymarket: the politics and macro tag groups, 400 markets per volume band,
  seed 2025.
* Any market that also appears in the original Phase 0 data is dropped from
  the extension (the windows touch at 2026-04-01).

*Snapshot, eligibility, features.* Identical to Phase 0 after D6: scheduled
close − 24 h, the symmetric-event rule, 0.05 ≤ p ≤ 0.95, ≥ 5 trades in the
7 days before the snapshot, clusters = UTC day of the scheduled close.

*Grade.* The frozen `models/grade_v0.json` (sha256 `d3c3c632…073b`), its
volume-only cuts and conformal widths, applied **unchanged**. Nothing is refit.
Its cut-offs come from Apr–Aug 2026, so grade shares in 2025 need not be 25%
each; counts are reported.

*Primary test for D7.* H1 (D − A excess Brier, within venue, venue-weighted)
on the **pooled out-of-sample set** = extension focus markets + the original
Phase 0 focus test set (485 markets). Weights = each venue's share of the
pooled set. Cluster bootstrap over days, 5,000 draws, seed 0.
**Pass if the 95% CI lies above 0.**

*Secondary (reported, not used for the decision).* On the pooled set: H1b
(price-matched), H1c (calibration slope), H2 (beats volume-only). On the
extension alone: H1, H1b, H1c, H2 and H4 coverage. By venue. Every estimate
with its smallest detectable effect.

*How to read it.* The original Phase 0 result (fail) remains the primary
pre-registered result and is not replaced. This is the third test of the same
frozen grade (Phase 0, 2024 election, D7); all three are reported side by side.

## Related studies (registered separately)

* **Study 2: cross-venue agreement grade (XV1)**, registered 2026-12-14 after v0 failed D7: `docs/PREREG_CROSSVENUE.md`.
