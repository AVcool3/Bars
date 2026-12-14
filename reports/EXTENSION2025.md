# 2025 history extension: the frozen grade on more independent days (D7)

Plan written and pushed before any 2025 data was downloaded: `docs/PREREGISTRATION.md`, deviation D7. The grade is the frozen `models/grade_v0.json`, applied unchanged.

## Headline

The pre-registered test (pooled H1) **did not pass**: the interval still includes zero.
Estimate -0.0178, 95% CI -0.0591 to +0.0145, smallest detectable effect 0.053 (was 0.222 on the original test set alone).

| Set | Markets | Independent days | Closes |
|---|---|---|---|
| 2025 extension | 1407 | 265 | 2025-01-10 → 2026-04-01 |
| Original Phase 0 test | 485 | 51 | 2026-10-03 → 2026-12-10 |
| **Pooled** | **1892** | **316** | |

Markets dropped because they were also in the original data: 4.

## Pooled (the decision)

| Test | What it checks | Estimate | 95% CI | Smallest detectable | Result |
|---|---|---|---|---|---|
| H1 | Grade-D markets end up further from the truth than grade-A (excess Brier, D − A) | -0.0178 | -0.0591 to +0.0145 | 0.053 | fail |
| H1b | Same check at the same displayed price (price-matched Brier gap, D − A) | -0.0139 | -0.0584 to +0.0187 | 0.055 | fail |
| H1c | Grade-D prices are noisier (calibration slope A − D) | -0.1578 | -0.5947 to +0.1698 | 0.546 | fail |
| H2 | The grade beats a volume-only check | +0.0032 | -0.0162 to +0.0207 | 0.026 | fail |

Grade counts: A 387, B 361, C 526, D 618.

| Venue | Markets | Days | D − A | 95% CI |
|---|---|---|---|---|
| kalshi | 744 | 190 | -0.0219 | -0.0799 to +0.0285 |
| polymarket | 1148 | 233 | -0.0152 | -0.0644 to +0.0206 |

## 2025 extension alone

| Test | What it checks | Estimate | 95% CI | Smallest detectable | Result |
|---|---|---|---|---|---|
| H1 | Grade-D markets end up further from the truth than grade-A (excess Brier, D − A) | -0.0323 | -0.0703 to +0.0016 | 0.051 | fail |
| H1b | Same check at the same displayed price (price-matched Brier gap, D − A) | -0.0260 | -0.0684 to +0.0084 | 0.055 | fail |
| H1c | Grade-D prices are noisier (calibration slope A − D) | -0.3241 | -0.6604 to +0.0367 | 0.498 | fail |
| H2 | The grade beats a volume-only check | +0.0008 | -0.0209 to +0.0230 | 0.031 | fail |

Grade counts: A 304, B 268, C 402, D 433.

| Venue | Markets | Days | D − A | 95% CI |
|---|---|---|---|---|
| kalshi | 539 | 149 | -0.0510 | -0.1136 to +0.0027 |
| polymarket | 868 | 212 | -0.0207 | -0.0651 to +0.0231 |

## Original Phase 0 test (re-computed with the frozen grade)

| Test | What it checks | Estimate | 95% CI | Smallest detectable | Result |
|---|---|---|---|---|---|
| H1 | Grade-D markets end up further from the truth than grade-A (excess Brier, D − A) | +0.0349 | -0.2314 to +0.0787 | 0.222 | fail |
| H1b | Same check at the same displayed price (price-matched Brier gap, D − A) | +0.0228 | -0.0542 to +0.1377 | 0.137 | fail |
| H1c | Grade-D prices are noisier (calibration slope A − D) | +0.7489 | -1.7581 to +34.8449 | 26.145 | fail |
| H2 | The grade beats a volume-only check | +0.0146 | -0.0642 to +0.1220 | 0.133 | fail |

Grade counts: A 83, B 93, C 124, D 185.

| Venue | Markets | Days | D − A | 95% CI |
|---|---|---|---|---|
| kalshi | 205 | 41 | +0.0666 | -0.0149 to +0.1227 |
| polymarket | 280 | 21 | +0.0117 | -0.4394 to +0.0587 |

## Do the frozen 90% move intervals still cover 90% in 2025?

| Grade | Coverage | Half-width | n |
|---|---|---|---|
| A | 88.2% | ±0.65 | 304 |
| B | 92.9% | ±0.50 | 268 |
| C | 96.3% | ±0.50 | 402 |
| D | 93.5% | ±0.47 | 433 |

## How to read this

* The original Phase 0 result (fail) stays the primary pre-registered result. This is the third test of the same frozen grade (Phase 0, 2024 election, D7); all three are reported side by side.
* The grade's cut-offs come from Apr–Aug 2026, so 2025 grade counts need not be 25% each.
* Excess Brier rewards timid prices (deviation D2), so H1b and H1c are reported next to H1.
* Aggregate statistics only; raw venue data stays in data/ (git-ignored).
