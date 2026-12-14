# Phase 0 results: does the grade predict how wrong a price turns out to be?

Generated 2026-12-14T06:08:32+00:00 by `scripts/run_phase0.py`, following [docs/PREREGISTRATION.md](../docs/PREREGISTRATION.md) (deviations D1–D3 listed there).

**Sample:** 1660 eligible resolved markets (1137 train / 523 test). Decisions use the **485 politics + macro test markets** (51 events). Test markets by venue: {'kalshi': 225, 'polymarket': 298}.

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

| Grade | Markets | Events | Mean excess Brier | 95% CI | Brier | Calibration slope | Median $ volume (7 d) |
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

## Notes

- Aggregate statistics only; raw Kalshi data is not stored in the repo (docs/DATA_POLICY.md).
- Bootstrap CIs resample whole events, because markets within one event move together.
- Excess Brier rewards timid prices (deviation D2), so H1b and H1c are reported next to H1.
