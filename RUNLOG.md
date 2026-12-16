# RUNLOG: overnight Error Bars build (started 2026-12-14 04:30 UTC, ~8 h)

Compact log so the run can resume after an interruption or context
compaction. Newest entries at the bottom of each section.

## Identifiers
- Repo: AVcool3/Bars (private). Work branch: `claude/magical-cori-82vv53`. `main` untouched.
- Python venv: `.venv` (Python 3.13). Node 22 for `frontend/`.
- Reused code: Kalshi REST client + history fetcher from AVcool3/Market-MakingTests-Hone (`hone_mm/data/kalshi.py`, `history.py`), copied with attribution.

## Endpoints checked 2026-12-14
- Kalshi `https://external-api.kalshi.com/trade-api/v2` — public; historical cutoff 2026-10-14 (older trades/markets via `/historical/*`).
- Polymarket Gamma `https://gamma-api.polymarket.com/markets?closed=true&end_date_min=..` — outcomes in `outcomePrices`; `closedTime` = when trading stopped.
- Polymarket Data API v2 `https://data-api.polymarket.com/v2/trades?condition=<conditionId>&limit=1000&cursor=..` — one row per fill, **taker wallet only** (no counterparty); `price` is the traded outcome's price; `outcome_index` 0 = Yes.
- Gemini `https://api.gemini.com/v1/prediction-markets/events` — public.
- Deribit public API — reachable. CME (FedWatch) — **blocked** from this container.

## Plan (tasks)
1. Scaffold + pre-registration (docs/PREREGISTRATION.md, committed before data)
2. Downloads (background): Kalshi + Polymarket resolved markets
3. Metrics library + tests
4. Phase 0 backtest
5. Multi-source bars + consensus
6. API
7. React frontend (delegated to a background agent, no git)
8. Attacker simulation (delegated to a background agent, no git)
9. Polymarket book recorder
10. Independent review, TESTING.md, MORNING-REPORT.md

## Decisions
- ~04:35 Primary price = last trade before s (both venues); Kalshi mid is a robustness check.
- ~04:35 Wash measure = round-trip heuristic, because v2 trades carry only the taker wallet.

## Status / blockers
- Times are UTC on 2026-12-14, taken from commit times (entries marked ~ are approximate).
- ~04:38 USER: prioritise politics/elections, then economic/macro. Logged as pre-registration deviation D1 (before any results). Samplers changed accordingly; 2024 election added as a second out-of-sample check.
- ~04:39 Kalshi historical candles use `close`/`volume`, live ones `close_dollars`/`volume_fp` — parser accepts both.
- ~04:39 Polymarket Gamma pages are 100 rows max; v2 trades ignore time filters and return newest first, so we page back and stop past the window.
- ~04:40 Full downloads started in background: logs in data/logs/{kalshi,polymarket}.log (resumable: re-run the same scripts).
- 04:46 Metrics library + 37 tests passing (liquidity, wallets incl. ring detection, calibration, conformal, consensus, time-travel test, synthetic end-to-end).
- ~04:46 FINDING: excess Brier E = (p-q)(2p-1) — penalises over-extreme prices but rewards timid ones. Kept H1 as registered; added H1b (price-matched Brier gap) and H1c (calibration-slope gap) as deviation D2, validated on synthetic data first.
- ~04:48 Kalshi main sample = 1,055 markets but only 102 politics. Supplementary politics sampler running (D3), log data/logs/kalshi_politics.log. Polymarket sample = 3,201 (1,600 politics, 1,121 macro, 480 other).
- ~04:45 Frontend delegated to a background agent (works only in frontend/, no git).
- 05:01 Synthetic pipeline test was underpowered at the default noise (effect right direction, CIs crossing 0 with ~900 test markets). Test now plants a clear effect (noise_scale 1.6) so it checks plumbing; every hypothesis now also reports a minimum detectable effect (MDE ≈ 2.8 SE) so a real-data "fail" can be read as "no effect" vs "not enough data". **Power is the main risk for real data.**
- 05:01 Kalshi downloads crashed on a 404 from candles (market in the other store near the historical cutoff). Fixed: try the other store, skip a bad market instead of stopping. Restarted; main Kalshi sample finished.
- 05:07 Multi-source bars live: Kalshi + Gemini + Deribit options-implied for BTC thresholds. Options maths checked against call-spread finite differences (skew term included). Live check: BTC > $47,750 tonight — Kalshi 0.53, Gemini 0.53, Deribit 0.538.
- 05:07 `/v1/reliability` FastAPI service + offline contract tests (fake fetchers, model trained on synthetic data, reloaded from JSON exactly as in production).
- 05:11 Politics first: reviewed Kalshi↔Polymarket event table (2028 winner, Dem nominee, Rep nominee; 129 candidate pairs). First snapshot: quotes **cross** for several candidates (e.g. Ossoff Kalshi 0.15/0.16 vs Polymarket 0.172/0.173). Recorder running every 15 min for 6 h → reports/CROSS_VENUE.md.
- 05:16 2024 election check (D1): 529 Polymarket politics markets (Oct–Dec 2024) downloading; frozen-grade evaluator + transfer test added.
- 05:17 Frontend follow-up delegated (live API hook, Cross-venue page, MDE + 2024 sections on Evidence).
- 05:20 Macro: Jan + Mar 2027 FOMC decisions matched Kalshi↔Polymarket (outcome codes C26/C25/H0/H25/H26). Recorder restarted (detached) to include them.
- 05:21 MCP server (`python -m bars.mcp_server`): `check_odds`, `explain_grades`. Live: Fed Jan-2027 +25bp — Kalshi 76%, Polymarket 78%.
- 05:22 Real-data build check (Kalshi only, no results looked at): 3,080 markets built, 763 eligible (430 politics, 234 macro). Most exclusions are prices already decided (<5% or >95%) a day before close.
- 05:24 Attack lab finished: GradeV0 almost never worsens under attack, and wash trading / split pumps can *raise* it (volume, trade count, freshness are what wash trades fake). Manipulation warning flags added as exploratory (D5). Wash-ring false alarm with several market makers confirmed and fixed.
- 05:26 Frontend: live API box, Cross-venue page, MDE + 2024 sections (58 frontend tests, build clean).
- 05:40 Independent review (separate agent, no results computed) found 10 defects; the largest: early-closing markets make the snapshot depend on the outcome. All fixed before any real result (D6). Scheduled-close fields being fetched for every market (data/kalshi/schedule.csv, data/polymarket/schedule.csv).
- 05:45 All downloads complete: Kalshi 3,982 markets (1,055 main + 2,927 politics), Polymarket 3,201, 2024 election 529.

## Final (10:50 UTC)
- Cross-venue recorder stopped after its 06:18 snapshot (cloud container paused while the session was idle), not at 10:45 as planned. Final summary: 6 snapshots over 1.2 h, 108 pairs; mean gap 0.41 pts; crossed 52.9%; crossed >2¢ 0.9%.
- Final checks: 96 Python tests passed (1 network test deselected); 79 frontend tests passed; build clean; screenshots regenerated.

## Afternoon: 2025 history extension (D7)
- 17:36 D7 written into docs/PREREGISTRATION.md and pushed before any 2025 data was downloaded. Window 2025-01-01→2026-04-01, politics + macro, frozen grade, pooled H1 is the decision.
- 17:40–18:47 Downloads (no failures): Kalshi 2,984 markets (main focus sample + politics sampler), Polymarket 2,909. Schedules fetched for all.
- 18:53 `scripts/run_extension2025.py` (grade fingerprint checked first): 1,407 new markets over 265 days, 4 dropped as overlap. **Pooled H1 −0.018, CI −0.059 to +0.014, MDE 0.053: fail.** H1b/H1c/H2 fail. 2025 alone points the wrong way.
- 18:54 Exploratory follow-up (`scripts/explore_extension2025.py`, not pre-registered): quoted-spread lead reversed; tightest-spread quartile was the least accurate.

## Evening: Study 2 pre-registered (cross-venue agreement grade)
- 19:17 Cloud recorder block ended at the 2-hour background limit and was not restarted in-session (limit reached). Summary refreshed: 14 snapshots over 14.1 h, mean gap 0.41 pts, crossed >2¢ 1.0%.
- 19:35 `docs/PREREG_CROSSVENUE.md` + frozen `bars/grade_xv.py` (sha256 in reports/grade_xv1_code.sha256) + 13 synthetic tests, pushed before any resolved cross-venue history was matched or downloaded. Primary test uses the consensus price because a per-venue test would partly pass by arithmetic (found while writing the null test).

## 2026-12-16: Study 2 stage 1 (matching) and stage 2 (census)
- Blind metadata crawl (allowlist strips prices, volumes, results, actual close times): 22,671 settled Kalshi markets (4,711 events) in politics/elections/Fed series; 10,091 closed Polymarket events (crawled month by month, because Gamma stops paging at about 2,000 results).
- 3,576 candidate pairs -> 1,120 after the outcome rule (X1) -> pass 1 (8 reviewers): 169 matches -> pass 2 (isolated reviewers, re-run after scratch-folder exposure, X2; extended to all pass 1 matches, X3): 137 upheld.
- Fed "25+ bps" bucket no longer paired (X4).
- Final: 134 events, 492 outcome pairs, about 74 independent days. H1 expected to be inconclusive (expected smallest detectable effect about 0.1); H6 is the retrospective test to watch.

## 2026-12-16: Study 2 stages 3 and 4 (result)

* Stage 3: schedules and trades for all 492 pairs (Kalshi historical endpoint fallback on 404). 112 eligible pairs, 50 events, 39 days. Cut-offs 1/2/5 points, frozen and pushed (`388dc19`) with the stage 4 runner before any outcome. Deviations X5–X8: outcome rule, statistic details, float-tie fix (new fingerprint), >20-point mismatch sensitivity check, disclosure that the dry run showed H6.
* Stage 4, first run: the Polymarket result query lacked `closed=true`, so 0 results came back and 0 pairs were scored (X9). Fixed and re-run.
* Official run: 111 pairs / 39 days (1 pair settled differently: KXINAUG-25-BG). H1 +0.045 [−0.095, +0.139], MDE 0.163: inconclusive, so the decision passes to the prospective test. H6 +0.0053 [−0.0009, +0.0119]: not passed, and ~0 without the busiest day or the >20-point pairs. H3 +0.030 [−0.010, +0.056].
* Evidence page: new Study 2 section reading `xv_study2.json`, with 2 new frontend tests.

## 2026-12-16 evening: pivot to claim verification

* User pasted an outside review and asked to start the pivot. Each review finding was reproduced in code before fixing (see the table in `docs/PIVOT.md`).
* Three agents worked in parallel on separate files: backend honesty fixes (`bars/live.py`, consensus, conformal, grade missing-data, MCP), matching and packaging (`event_map.fed_outcome`, `match.py` settlement fields, `bars/paths.py` + `setup.py`), and the frontend (new contract, Verify page, copy).
* Integrator (this session): `bars/verify.py` + `bars/api/verify_fetchers.py` + `POST /v1/verify`, `tests/test_verify.py`, `scripts/make_verify_examples.py` (site examples generated from the real engine), `docs/PIVOT.md`, `docs/LICENSING.md`, Study 2 errata (`scripts/xv_erratum_h3.py`).
* Found while integrating: the next-day move model's target was the price at close (`phase0.py` `price_next`), so its ranges averaged 72–86 points wide. The earlier "coverage held" claim is retracted, and the range is off in the live API (`MOVE_ENABLED = False`).

## 2026-12-16 evening: claim benchmark (in progress)
* Protocol `docs/BENCHMARK_PROTOCOL.md` committed before labelling (c67d094); change log records the bucket-sum rule fix, collector edge cases and the multi-number rule, all decided before labels or verifier output.
* 4 topic collectors → 199 sentences; `scripts/bench_assemble.py` → 120 claims, 75 articles, 36 dev / 84 test (seed 2026). One exclusion (explanatory KQED sentence).
* `bars/history.py` + `scripts/bench_tools.py` give the market as of a past time; `verify_fetchers.historical(t)` runs the verifier as of then. Tested offline (tests/test_history.py).
* Scoring (`scripts/run_benchmark.py`) and agreement (`scripts/bench_agree.py`) committed (f83906f) while labelling, before any verifier run.
* Two independent label passes running (A, B; each split over two labellers, separate folders, no verifier access).
* Labelling finished: two passes, kappa 0.88, 5 adjudicated. During labelling, labellers raised sentences that quote earlier prices on purpose. The rule (judge dated numbers at the named time, judge "from X to Y" on the current number) was logged and applied before any checker run.
* Supplementary injected-error set pre-registered (low natural error rate). Dev runs 1–3 drove general checker fixes, each logged and unit-tested. Frozen (aee60a7), then the test set ran once.
* Test: error rate 4.8%; recall 3/4; false alarms 6/80 (7.5%); injected recall 45/46. All 7 checker mistakes are sentence-parsing problems. Report: `reports/BENCHMARK.md`. Verify page section: `BenchmarkSummary.jsx`.
