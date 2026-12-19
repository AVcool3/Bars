# Morning report: Error Bars overnight build (2026-12-14)

Branch `claude/magical-cori-82vv53` on AVcool3/Bars. Nothing was pushed to `main`.
Times are UTC.

## Update (2026-12-18): a trained model can't beat the market price (Study 3)

Full write-up: `reports/FORECAST_MODEL.md`. Plan pushed before training: `docs/PREREG_MODEL.md`.

* **Question:** can a model trained on past markets turn the price into a better probability?
* **Setup:**
  * Trained on 1,411 politics and macro markets closing Jan 2025 – Mar 2026.
  * Inputs: the price 24 h before close plus 19 trading measures.
  * Scored once on 1,500 markets closing Apr – Dec 2026.
  * To pass, it had to beat both the raw price and a recalibration of it.
* **Result: fail.** Brier scores: market price 0.1461, recalibrated 0.1462, model 0.1484 (lower is better).
  * The model was significantly worse than recalibration (−0.0023, CI −0.0040 to −0.0001).
  * It was no better than the price (−0.0024, CI −0.0045 to +0.0002).
  * Development had already shown the same: none of the 19 candidates beat recalibration in any quarter.
* **Meaning:** a day before close, these prices are about as well calibrated as the data can show. That supports the pivot: report the market's number correctly rather than try to beat it.
* **Data export:** all the data was sent as two zips. The core zip has the model-ready tables, the sentences and a README with every column. The raw zip has the raw trades. Both are for personal use (Kalshi terms).
* The Evidence page has a new "Fifth check" section.

## Update (late evening, 2026-12-16): the claim benchmark

Full write-up: `reports/BENCHMARK.md`. Protocol and every change, with dates: `docs/BENCHMARK_PROTOCOL.md`.

* **120 real published sentences** quoting Kalshi or Polymarket (75 articles: Fox Business, Newsweek, CNBC, Decrypt, Fortune and others), split by article into 36 dev and 84 test.
* **Two independent labelling passes by AI agents** (not people), plus an adjudicator for the 5 disagreements. They agreed on 98% of labels (kappa 0.88).
* **Published numbers are mostly right: 8 of 119 were wrong (6.7%).** Five were *stale* (accurate within the previous 72 hours, but the price had moved). None named the wrong venue.
* **Checker, frozen, run once on test:**
  * flagged 6 of 80 correct sentences (7.5%, CI 2.4–13.9%);
  * caught 3 of 4 real errors (too few to measure);
  * caught **45 of 46 deliberately wrong numbers** (97.8%, CI 92.9–100%).
* **The weak point is reading sentences, not prices.** Every false alarm was a parsing problem: "Eighty-two percent" spelled out, "rose 32% from 35% to 67%", "two hikes", "Back on November 1" taken as the contract's month, a "4.1%" unemployment threshold read as the probability.
* **Product implication:** a checker that catches errors is useful but addresses a smaller problem than assumed. A **time and source stamp** ("77% on Polymarket as of 14:00 ET; now 71%") applies to every sentence. **Not tested:** finding the market from the sentence. The checker was told which market each sentence was about.
* The Verify page has a new "How well does it work?" section with these numbers.
* Tests: 274+ Python and 117 frontend tests pass, and the site builds.

## Update (evening, 2026-12-16): the pivot to claim verification

Read `docs/PIVOT.md` first. Short version:

* **New product: `POST /v1/verify`** (`bars/verify.py`) and a **Verify page** on the site. Give it a sentence like "Markets imply a 58% chance the Fed cuts rates in March" plus the market id. It checks:
  * the stated number against the live bid, ask and last trade;
  * how fresh the price is;
  * when the number was quoted;
  * whether the market is still open;
  * whether the sentence matches what the contract pays on. "Cuts rates" against a contract that pays only on exactly 25 bp fails, and the engine adds up the Fed buckets to give the probability the sentence actually claims.
  * the same question on other venues.
  
  It returns a verdict and a corrected sentence. 38 offline tests. A live check on the real January 2027 Kalshi Fed market worked end to end. An MCP tool, `verify_claim`, exposes it to AI agents.
* **Outside review fixes (each reproduced first):**
  * The consensus is now equal-weight. It used to depend on which venue you asked about.
  * The API and React disagreed on the consensus shape, so the consensus row never showed. Fixed.
  * Disagreement is now the range, so a 7-point gap shows as 7 points.
  * No more "±" bars built from historical frequencies.
  * No liquidity tier when trading data is missing.
  * A 50 bp cut was being coded as 25 bp. Fixed; the 13 Study 2 Fed pairs were re-checked and none changed.
  * Crypto matches with missing settlement details are now "unconfirmed".
  * Feature keys match between the API and the site.
  * The model files now ship in the installed package.
* **Correction to what I said earlier:** the "next-day ranges held up (88–96% coverage)" claim was wrong. They covered that often only because they averaged **72–86 points wide**: their model was trained on the price at close, which is almost the outcome, not on a 24-hour move. The live API no longer shows them until the model is retrained.
* **Study 2 errata:** the H3 bootstrap fix gives +0.030, CI +0.001 to +0.049. That's a post-hoc lead, not a finding. The 10%-wide price bins in H1 can create a gap with no miscalibration. See `reports/XV_STUDY2.md`.
* **Licensing is an open blocker for any commercial use:** `docs/LICENSING.md`.
* **Competitors:** cross-venue matching is crowded (CoinStats, PMXT, Prediction Hunt, Struct; Orrery and the Settlement Registry compare rules). I could not confirm the review's Octagon "trust index" or the products it named as "pdata" and "Prediction.com".

## Update (2026-12-16): Study 2 result, cross-venue agreement grade (XV1)

Pre-registered in `docs/PREREG_CROSSVENUE.md`, run once. Full table: `reports/XV_STUDY2.md`. The Evidence page has a "Fourth check" section.

* **Matching:** 134 events / 492 outcome pairs, matched blind and reviewed twice. Only **111 pairs over 39 independent days** survived the eligibility filters. Most pairs had a venue that stopped trading early, a price already below 5% or above 95%, or fewer than 5 trades.
* **Letter (H1): inconclusive.** D − A Brier gap +0.045, 95% CI −0.095 to +0.139. It points the right way but could only detect an effect of 0.16, so under the pre-set rule the decision passes to the prospective test.
* **Bar width (H6): not passed.** +0.0053, CI −0.0009 to +0.0119. It drops to about 0 without the busiest day (an end-of-2025 cluster) or without the 3 pairs more than 20 points apart. So the near-miss came from a handful of pairs that look like mismatches, not a broad effect.
* **Busier venue more right (H3):** +0.030, CI −0.010 to +0.056. Not significant, but the most promising secondary result.
* **The venues settled one pair differently:** Kalshi and Polymarket gave different results on one "Who will attend Trump's inauguration?" pair. Two independent review passes had judged it the same question. Together with the 30–65 point "disagreements" that look like different questions, this is direct evidence that **matching is the hard part**.
* **Process notes, all logged in the plan before outcomes:** a floating-point tie bug that split identical 1-point gaps across letters (fixed, X7); a Polymarket query bug that made the first stage 4 run score zero pairs (fixed and re-run, X9); and H6 was seen early in a code dry run (disclosed, X8).

**What this means for the product:** neither study shows that a public signal can tell you which prices are wrong, which is what efficient markets would predict. The defensible product is (1) verification of sentences quoting these markets (see the pivot update above), (2) cost-to-move a price from the order book, which is a fact rather than a forecast, and (3) careful cross-venue matching with settlement-rule warnings. The site should show the Kalshi–Polymarket gap as information, with no letter, until the prospective test decides.

## Update (afternoon, 2026-12-14): 2025 history extension (D7)

The overnight test failed mostly for lack of independent days (51). So I extended the history back to Jan 2025 – Mar 2026 (politics + macro only), applied the **frozen** grade unchanged, and pooled it with the original test set. The plan was written and pushed before any 2025 data was downloaded (`docs/PREREGISTRATION.md`, D7).

| Set | Markets | Independent days |
|---|---|---|
| 2025 extension | 1,407 | 265 |
| Original Phase 0 test | 485 | 51 |
| **Pooled** | **1,892** | **316** |

**Pre-registered result (pooled H1, D − A excess Brier): fail.** Estimate −0.018, 95% CI −0.059 to +0.014. The smallest detectable effect dropped from 0.22 to **0.053**, so this time the test had real power. H1b, H1c and H2 also fail; on its own, the 2025 data points the *wrong* way (grade-D markets slightly more accurate than grade-A, CI −0.070 to +0.002).

**What this means:** "not enough data" no longer explains the null. The v0 liquidity grade, measured one day before close, does **not** tell you which prices are wrong. The CI rules out grade-D markets being worse than grade-A by more than about 0.015 excess Brier. The 90% move intervals covered 88–96% by grade, but see the correction at the top: they were 72–86 points wide, so that coverage says nothing useful.

**Exploratory (not pre-registered, leads only), `reports/EXTENSION2025_EXPLORATORY.md`:** the overnight lead that the Kalshi quoted spread tracks error (+0.22) **reversed** in 2025 (−0.14). The tightest-spread quarter of markets was the *least* accurate (+0.056 excess Brier, CI +0.001 to +0.114). One possible reading: money and tight quotes flow to the markets that are genuinely contested or news-heavy, so liquidity follows uncertainty instead of fixing it. That is a hypothesis to pre-register, not a finding.

Also added since the morning: auto-start scripts that keep the recorder running on your own Mac, Windows or Linux machine (`scripts/autostart/README.md`), and a cloud recorder that has been running again since 17:30.

Full report: `reports/EXTENSION2025.md`. The Evidence page now has a "2025 history extension" section.

**Next study, pre-registered the same evening:** a grade built on whether Kalshi and Polymarket agree (`docs/PREREG_CROSSVENUE.md`). The grade code and every test statistic are frozen (fingerprinted) before any matched history is collected. Its primary test uses the consensus price, and it runs in four stages (match → count → prices and cut-offs → outcomes), each pushed before the next.

## The short version (from the overnight run; see the update above for the 2025 result)

1. **Everything for the product exists and is tested.** That covers the API (`/v1/reliability`), an MCP tool so AI agents can check odds before using them, the React site (badge, evidence, cross-venue, attack lab), multi-source bars (Kalshi, Polymarket, Gemini and Deribit options) and 96 offline Python tests (all passing on a fresh clone of the branch) plus 79 frontend tests in 8 files (all passing; build clean).
2. **The pre-registered backtest did NOT confirm that the v0 grade predicts accuracy.** The direction was right on 2026 data, but nothing was significant. The smallest effect the test could detect (0.22) is about 5× larger than any plausible effect, because 485 test markets fall into only **51 independent days**. Election night alone dominates. Read it as "not enough independent data yet", not "proven useless". The 2024 election check, using the grade frozen from 2026, is also null and points slightly the other way.
3. **The attack simulation found a design flaw:** the v0 grade *rewards* activity. In the simulator, wash trading cost nothing and **improved** the grade in 56% of runs. Warning flags now sit next to the grade, and the grade itself needs redesigning (see "What to do next").
4. **Matching the same question across venues works.** It covers the 2028 presidential winner and both party nominations (129 candidate pairs) plus the Jan and Mar 2027 Fed decisions (10 outcome pairs). Kalshi and Polymarket agree closely: over 6 snapshots (1.2 h) the mean gap was 0.41 points. Quotes "cross" in about half of snapshots, but **only ~1% cross by more than 2¢, which is less than Kalshi's fee.** I said earlier that the venues "already cross" for candidates like Ossoff; those crossings are within fees.
5. **An independent code review caught 10 real defects before any result was computed.** The worst: early-closing markets made the snapshot depend on the outcome. All 10 are fixed and documented as deviation D6. Late in the night I also found that `.gitignore` had hidden the download code and the site's data files from git. That is fixed now, and a fresh clone passes the tests.

## What was built (where to look)

| Piece | Files | Tests |
|---|---|---|
| Pre-registration + 6 logged deviations | `docs/PREREGISTRATION.md` | — |
| Data: Kalshi (3,982 markets), Polymarket (3,201), 2024 election (529) | `bars/data/`, `scripts/download_*.py` | resumable; raw data git-ignored |
| Features (no look-ahead), grades v0/v1, volume baseline | `bars/features.py`, `bars/grade.py` | time-travel test, synthetic ordering |
| Phase 0 engine | `bars/phase0.py`, `scripts/run_phase0.py` | planted-effect, frozen-transfer, split, review-fix regression tests |
| Results | `reports/PHASE0.md`, `reports/phase0_results.json`, `reports/election2024.json` | — |
| Multi-source bars | `bars/sources/` (Deribit options-implied with skew correction, contract matching, reviewed political/Fed event table) | options maths checked against call-spread finite differences |
| API + MCP | `bars/api/app.py`, `bars/live.py`, `bars/mcp_server.py` | offline contract tests (fake fetchers) |
| Manipulation flags | `bars/flags.py` | future-trade, push, threshold tests |
| Attack lab (simulation only) | `bars/sim/`, `reports/ATTACKS.md` | order book, attacks, gym env |
| Cross-venue recorder | `scripts/record_cross_venue.py`, `reports/CROSS_VENUE.md` | — |
| React site | `frontend/` (see `frontend/screenshots/`) | Vitest + build |
| Testing guide | `docs/TESTING.md` | what each test protects against |

Run it:

```bash
. .venv/bin/activate && python -m pytest
```

```bash
uvicorn bars.api.app:app --port 8000
```

```bash
cd frontend && VITE_API_URL=http://localhost:8000 npm run dev
```

## Phase 0 results (real data, pre-registered)

1,660 eligible markets: 1,137 in train and 523 in test. Decisions use the **485 politics + macro test markets**, which cover 359 events but only 51 independent days.

| Test | Estimate | 95% CI | Smallest detectable | Result |
|---|---|---|---|---|
| H1: D − A excess Brier | +0.035 | −0.231 to +0.079 | 0.22 | fail |
| H1b: same, at equal price | +0.023 | −0.054 to +0.138 | 0.14 | fail |
| H1c: calibration slope A − D | +0.75 | −1.8 to +35 | — | fail |
| H2: beats volume-only | +0.015 | −0.064 to +0.122 | 0.13 | fail |
| H3: permutation (within day) | p = 0.065 | — | — | fail |
| H4: 90% move intervals | 88–95% by grade | CIs include 90% | — | fail (rule) |

What's worth following up. All of these are exploratory or secondary, and several comparisons were made, so treat them as leads rather than findings:
- **The Kalshi quoted spread is the input that tracks error best** (Spearman +0.22). The v0 grade gives it only one vote out of seven.
- **Kalshi on its own:** the price-matched gap was +0.068, with a CI from −0.001 to +0.136, so it sits right at the edge.
- **Markets that did not close early:** D − A was +0.064, with a CI from +0.013 to +0.142.
- **Excluding election nights:** the price-matched gap was +0.084 with a wide CI.
- **2024 election, frozen grade (237 markets, 26 days):** H1 was −0.040, with a CI from −0.23 to +0.06, so null.

**My read:** liquidity alone, combined the v0 way, is at best a weak predictor of accuracy one day before close. The current data can't tell "weak" apart from "none". The quoted spread and the cross-venue consensus are the more promising signals.

## Attack lab (simulation only, never run against live markets)

Over 1,100 attacked markets, the grade got *worse* in at most 2% of runs for any attack. Price pushes are cheap in thin books: roughly $2 per cent of move at $44 of depth, versus $85 at $11k. Spreading the buys across 20 new wallets moved a thin market about 52¢. A wash ring of 20 wallets cost $0 in the sim (no fees) and raised the grade in 56% of runs. Fixes that came out of this:
- Warning flags: share of volume in the final hour, last trade far from the 24 h average price, and share of volume from new wallets.
- A wash-ring detector bug (it flagged honest markets that had several market makers) is fixed and has a regression test.
- Proposals for the next grade:
  - Activity inputs can only lower a grade, never raise it.
  - Add the final-hour volume share as an input.
  - Show a robust 24 h price next to the last trade.

## The independent review (why the numbers above can be trusted more than the first draft)

A separate agent audited the code and was told not to compute any results. Its findings, all fixed before the real run (D6 in the pre-registration):
1. The snapshot was anchored to the actual close, which moves earlier when an event happens, so the snapshot depended on the outcome. It now uses the scheduled close, and events where every market closes together keep the actual close.
2. Kalshi and Polymarket gaps were pooled, which turned a venue difference into a fake grade effect. Gaps are now computed within each venue.
3. Clusters were too fine. They are now calendar days, so election night counts as a single shock.
4. The permutation test was too liberal; it now shuffles within venue × day.
5. Kalshi volume treated NO-side buys at the YES price, which made the grade partly a price signal. It now counts the cash actually paid.
6. Smaller issues: a tie-safe train/test split, a sampler bug, coverage CIs, one-sided books, and failed requests being marked as incomplete.

## Live examples from the night

| Market | Sources |
|---|---|
| BTC > $47,750 at 22:00 UTC Dec 14 | Kalshi 53%, Gemini 53%, Deribit options 53.8% |
| Fed hike 25 bp, Jan 2027 | Kalshi 76%, Polymarket 78% |
| 2028 winner, e.g. Ossoff | Kalshi 15–16¢, Polymarket 17.2–17.3¢ (crossed by 1.2¢, which is within fees) |

## Bugs found and fixed during the night (beyond the review)
- Kalshi candle 404s stopped the download partway; it now falls back to the other endpoint and skips the bad market.
- The synthetic pipeline test had too little power to detect its planted effect, so it now plants a stronger one.
- Report JSON contained `NaN`, which browsers reject, so the Evidence page would not have loaded. Reports are now written NaN-safe.
- **`.gitignore` hid `bars/data/` (all the download code) and `frontend/public/data/` (all the site's JSON).** Both are now committed, and a fresh clone passes the tests.
- Free (cost $0) attacks were missing from the attack chart because of the log axis. Fixed: the chart now has a "$0" lane that shows free attacks as diamonds.

## What to do next (ranked)

1. ~~Get more independent days.~~ **Done (D7, afternoon):** 316 pooled days brought the smallest detectable effect to 0.053, and the grade still failed. The next step is a different grade, not more data for v0. Updated ranking after D7: lead with cross-venue consensus (3) and the error-bar *widths* (which hold up), and treat the grade letter as unproven.
2. **Pre-register grade v1 before looking at any more data:**
   - quoted spread first;
   - activity inputs capped so they can only lower a grade;
   - final-hour share as an input;
   - several horizons (1 h, 24 h, 7 d).
3. **Lead the product with cross-venue consensus.** It is already useful and hard to fake: matching contracts across venues is the moat. Add more reviewed event rows (Senate 2028, CPI, payrolls).
4. **Record order books going forward** (`scripts/record_cross_venue.py` already records Polymarket depth for the top candidates). Depth history can't be bought later.
5. **Ship the MCP tool** (`claude mcp add error-bars -- python -m bars.mcp_server`). It is the fastest route to real users.

## Things I could not do
- CME FedWatch is blocked from this environment, so there is no FedWatch bar.
- The Live box in the React site was tested against a mocked API. Run the two commands above to see it against the real backend.
- The cross-venue recorder was meant to run until about 10:45 UTC but stopped after its 06:18 snapshot, most likely because the cloud container pauses when the session goes idle. The final summary therefore covers 6 snapshots over 1.2 hours (108 pairs with quotes on both venues): mean gap 0.41 points, quotes crossed in 52.9% of snapshots, crossed by more than 2¢ in 0.9%. For real long-running recording, run `scripts/record_cross_venue.py` on an always-on machine (a small VPS or your own computer), not in a cloud session.
