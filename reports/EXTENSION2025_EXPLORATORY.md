# 2025 extension: exploratory follow-up (NOT pre-registered)

These are leads, not results. The decision is the pre-registered test in `reports/EXTENSION2025.md`. Same 2025 politics+macro markets (1407 markets, 265 independent days), frozen grade applied.

## Excess Brier by grade (0 = as accurate as the price claimed; higher = worse)

| Grade | Markets | Days | Mean excess Brier | 95% CI |
|---|---|---|---|---|
| A | 304 | 124 | +0.0259 | -0.0067 to +0.0608 |
| B | 268 | 117 | +0.0015 | -0.0220 to +0.0252 |
| C | 402 | 153 | -0.0009 | -0.0208 to +0.0203 |
| D | 433 | 177 | -0.0099 | -0.0272 to +0.0072 |

## Spearman correlation of each feature with excess Brier

| Feature | Markets | Correlation |
|---|---|---|
| quoted_spread | 503 | -0.137 |
| concentration | 1407 | -0.074 |
| dist_from_half | 1407 | +0.060 |
| log_dollar_volume | 1407 | +0.060 |
| roll_spread | 1407 | -0.056 |
| log_trades | 1407 | +0.037 |
| volatility | 1398 | +0.021 |
| thin_hours_share | 1407 | +0.017 |
| log_amihud | 1404 | +0.014 |
| washlike_share | 868 | +0.013 |
| log_staleness | 1407 | -0.000 |

## Excess Brier by quoted-spread quartile

| Quartile | Markets | Days | Mean excess Brier | 95% CI |
|---|---|---|---|---|
| Q1 tightest | 126 | 56 | +0.0560 | +0.0007 to +0.1144 |
| Q2 | 126 | 58 | +0.0053 | -0.0292 to +0.0463 |
| Q3 | 125 | 68 | -0.0195 | -0.0426 to +0.0082 |
| Q4 widest | 126 | 66 | -0.0102 | -0.0373 to +0.0157 |

Aggregate statistics only; raw venue data stays in data/ (git-ignored).
