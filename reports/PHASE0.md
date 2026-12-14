# Phase 0 results: does the grade predict how wrong a price turns out to be?

Generated 2026-12-14T06:12:59+00:00 by `scripts/run_phase0.py`, following [docs/PREREGISTRATION.md](../docs/PREREGISTRATION.md) (deviations D1–D6 listed there).

**Sample:** 1660 eligible resolved markets (1137 train / 523 test). Decisions use the **485 politics + macro test markets** (51 independent days; 359 events). Test markets by venue: {'kalshi': 225, 'polymarket': 298}.

## Hypotheses

| | Test | Estimate | 95% interval | Smallest detectable | Result |
|---|---|---|---|---|---|
| H1 | Grade-D markets end up further from the truth than grade-A (excess Brier, D − A) | +0.0349 | -0.2314 to +0.0787 | 0.2215 | fail |
| H1b | Same check at the same displayed price (price-matched Brier gap, D − A) | +0.0228 | -0.0542 to +0.1377 | 0.1371 | fail |
| H1c | Grade-D prices are noisier (calibration slope A − D) | +0.7489 | -1.7581 to +34.8449 | 26.1450 | fail |
| H2 | The grade beats a volume-only check | +0.0146 | -0.0642 to +0.1220 | 0.1330 | fail |
| H3 | The gap beats random grades (permutation test) | +0.0349 | -0.0567 to +0.0422 | – | fail |
| H4 | 90% move intervals cover ~90% in every grade and are wider for D | +0.9140 | +0.8790 to +0.9459 | – | fail |

In plain English:

- **H1:** After adjusting for price, grade-D markets scored +0.0349 worse than grade-A (95% CI -0.2314 to +0.0787).
- **H1b:** At the same displayed price, grade-D markets had Brier scores +0.0228 higher (95% CI -0.0542 to +0.1377).
- **H1c:** Calibration slope of A minus D = +0.75 (95% CI -1.76 to +34.84); positive means D prices are too extreme/noisy.
- **H2:** Grade v0's D − A gap exceeds the volume-only gap by +0.0146 (95% CI -0.0642 to +0.1220).
- **H3:** Shuffling grades at random gave a gap above the real one in 6.5% of 1,000 tries.
- **H4:** Coverage by grade: A 93%, B 90%, C 88%, D 95%; half-widths: A ±0.65, B ±0.50, C ±0.50, D ±0.47.

## By grade (politics + macro test markets, grade v0)

| Grade | Markets | Days | Mean excess Brier | 95% CI | Brier | Calibration slope | Median $ volume (7 d) |
|---|---|---|---|---|---|---|---|
| A | 83 | 14 | -0.0486 | -0.0694 to +0.0164 | 0.1086 | 1.79 | $153,918 |
| B | 93 | 30 | -0.0280 | -0.0513 to +0.0001 | 0.1274 | 1.37 | $9,685 |
| C | 124 | 31 | +0.0150 | -0.0202 to +0.1040 | 0.1703 | 0.90 | $2,867 |
| D | 185 | 26 | -0.0061 | -0.0541 to +0.0181 | 0.1331 | 0.99 | $362 |

### volume_only

| Grade | Markets | Mean excess Brier | 95% CI |
|---|---|---|---|
| A | 101 | -0.0362 | -0.0602 to +0.0261 |
| B | 109 | -0.0105 | -0.0404 to +0.0451 |
| C | 91 | -0.0074 | -0.0460 to +0.0787 |
| D | 184 | -0.0024 | -0.0469 to +0.0244 |

### grade_v1

| Grade | Markets | Mean excess Brier | 95% CI |
|---|---|---|---|
| A | 103 | -0.0208 | -0.0472 to +0.0778 |
| B | 124 | -0.0381 | -0.0594 to +0.0229 |
| C | 132 | +0.0278 | -0.0133 to +0.0604 |
| D | 126 | -0.0215 | -0.0504 to +0.0151 |

## By category (all test markets)

| Category | Markets | D − A excess Brier | 95% CI | Price-matched gap | 95% CI |
|---|---|---|---|---|---|
| politics | 413 | +0.0500 | -0.0277 to +0.1345 | +0.0366 | -0.0020 to +0.1803 |
| macro | 72 | -0.2200 | -0.3634 to +0.1060 | +nan | -0.2288 to +0.1060 |
| other | 38 | too few | | | |

## By venue (politics + macro test markets)

| Venue | Markets | D − A excess Brier | 95% CI | Price-matched gap | 95% CI |
|---|---|---|---|---|---|
| kalshi | 205 | +0.0666 | -0.0149 to +0.1227 | +0.0678 | -0.0009 to +0.1359 |
| polymarket | 280 | +0.0117 | -0.4394 to +0.0587 | -0.0102 | -0.1451 to +0.1196 |

## Error bars (H4): 90% interval for the price 24 h later

| Grade | Test markets | Coverage | 95% CI of coverage | Half-width |
|---|---|---|---|---|
| A | 83 | 92.8% | 85.1% to 96.6% | ±0.649 |
| B | 93 | 90.3% | 82.6% to 94.8% | ±0.500 |
| C | 124 | 87.9% | 81.0% to 92.5% | ±0.500 |
| D | 185 | 94.6% | 90.3% to 97.0% | ±0.467 |

With ~100 markets per grade, coverage moves ±3 points by chance, so the registered 87–93% band can fail even for valid intervals; read the CIs.

## Robustness

- **kalshi_mid_price** (n=187): D − A = +0.0632 (95% CI -0.0283 to +0.1308)
- **without_election_nights** (n=205): D − A = -0.0147 (95% CI -0.1042 to +0.0905); price-matched +0.0842 (-0.0492 to +0.2064)
- **not_closed_early** (n=442): D − A = +0.0637 (95% CI +0.0129 to +0.1416)

## Which inputs track error (Spearman ρ with excess Brier, focus test set)

| Input | ρ | n |
|---|---|---|
| quoted_spread | +0.222 | 200 |
| washlike_share | -0.208 | 280 |
| volatility | +0.068 | 478 |
| log_amihud | +0.046 | 484 |
| concentration | -0.045 | 485 |
| log_trades | -0.043 | 485 |
| log_staleness | +0.030 | 485 |
| log_dollar_volume | -0.014 | 485 |
| roll_spread | -0.007 | 485 |
| thin_hours_share | -0.001 | 485 |

## Exploratory (not pre-registered): manipulation flags

18 of 485 focus test markets tripped at least one flag (final-hour volume, last trade vs 24 h average, fresh wallets; thresholds = training 95th pct).
exploratory: flags were designed after the plan was registered; too few flagged markets for a gap estimate (need 20).

## Notes

- Aggregate statistics only; raw Kalshi data is not stored in the repo (docs/DATA_POLICY.md).
- Bootstrap CIs resample whole days (clusters = calendar day of the scheduled close), because markets resolving the same day share shocks (D6).
- Excess Brier rewards timid prices (deviation D2), so H1b and H1c are reported next to H1.

## Second out-of-sample check: 2024 US election (Polymarket politics, frozen grade)

237 eligible markets from 26 independent days (clusters). Grade counts: A 32, B 44, C 82, D 79.

| | Test | Estimate | 95% interval | Smallest detectable | Result |
|---|---|---|---|---|---|
| H1 | D − A excess Brier (frozen grade) | -0.0399 | -0.2317 to +0.0595 | 0.2080 | fail |
| H1b | D − A Brier at the same price (frozen grade) | -0.1043 | -0.5194 to +0.0142 | 0.3811 | fail |
| H1c | Calibration slope A − D (frozen grade) | -0.2038 | -0.4718 to +0.1031 | 0.4106 | fail |

| Grade | n | mean excess Brier | 95% CI | calibration slope |
|---|---|---|---|---|
| A | 32 | +0.0408 | -0.1037 to +0.1738 | 0.63 |
| B | 44 | -0.0508 | -0.0825 to -0.0172 | 1.70 |
| C | 82 | -0.0273 | -0.0802 to +0.0060 | 1.20 |
| D | 79 | +0.0010 | -0.0702 to +0.0415 | 0.84 |

<!-- D7 extension section -->
## Third check: 2025 history extension (D7, frozen grade)

Pooled H1 over 1892 markets on 316 independent days: -0.0178 (95% CI -0.0591 to +0.0145), smallest detectable effect 0.053: **fail**. Full report: `reports/EXTENSION2025.md`.
<!-- D7 extension section -->
