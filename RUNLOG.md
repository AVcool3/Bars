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
- 04:40 Primary price = last trade before s (both venues); Kalshi mid is a robustness check.
- 04:40 Wash measure = round-trip heuristic, because v2 trades carry only the taker wallet.

## Status / blockers
- (filled in as the run goes)
- 05:15 USER: prioritise politics/elections, then economic/macro. Logged as pre-registration deviation D1 (before any results). Samplers changed accordingly; 2024 election added as a second out-of-sample check.
- 05:15 Kalshi historical candles use `close`/`volume`, live ones `close_dollars`/`volume_fp` — parser accepts both.
- 05:15 Polymarket Gamma pages are 100 rows max; v2 trades ignore time filters and return newest first, so we page back and stop past the window.
- 05:20 Full downloads started in background: logs in data/logs/{kalshi,polymarket}.log (resumable: re-run the same scripts).
- 05:50 Metrics library + 37 tests passing (liquidity, wallets incl. ring detection, calibration, conformal, consensus, time-travel test, synthetic end-to-end).
- 06:00 FINDING: excess Brier E = (p-q)(2p-1) — penalises over-extreme prices but rewards timid ones. Kept H1 as registered; added H1b (price-matched Brier gap) and H1c (calibration-slope gap) as deviation D2, validated on synthetic data first.
- 06:05 Kalshi main sample = 1,055 markets but only 102 politics. Supplementary politics sampler running (D3), log data/logs/kalshi_politics.log. Polymarket sample = 3,201 (1,600 politics, 1,121 macro, 480 other).
- 05:35 Frontend delegated to a background agent (works only in frontend/, no git).
