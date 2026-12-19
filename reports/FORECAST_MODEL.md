# Study 3: can a trained model improve prediction-market prices?

Plan, written and pushed before training: `docs/PREREG_MODEL.md`.
Code: `bars/forecast_model.py`, `scripts/run_forecast_model.py`.
Raw numbers: `reports/forecast_dev.json`, `reports/forecast_holdout.json`.

## Answer: no. The test failed.

A model trained on 1,411 Kalshi and Polymarket politics and macro markets
(closing January 2025 – March 2026) gave probabilities for 1,500 later markets
(April – December 2026, 216 close days). It saw the price 24 hours before close
plus 19 trading measures. It was **less accurate than the plain market price**.

| Forecast | Brier score (lower is better) | Log loss |
|---|---|---|
| Market price | **0.1461** | **0.4536** |
| Recalibrated price | 0.1462 | 0.4540 |
| Trained model | 0.1484 | 0.4634 |

Pre-registered tests (positive = the model is better; 95% CI resamples close days):

| Test | Estimate | 95% CI | Result |
|---|---|---|---|
| H1: model vs recalibrated price | −0.0023 | −0.0040 to −0.0001 | **Fail** (significantly worse) |
| H2: model vs market price | −0.0024 | −0.0045 to +0.0002 | **Fail** |
| (descriptive) recalibrated vs market | −0.0001 | −0.0012 to +0.0011 | no difference |

The model was worse in every group: Kalshi and Polymarket, politics and macro.

## How it was run

1. **Plan pushed first** (commit `fc6b146`): data, the 20 allowed inputs (all
   known at the snapshot; the outcome and anything after it excluded, checked
   by a test), the two baselines, the 19 candidate models, and the pass rule:
   beat **both** the market price and a recalibration of it.
2. **Model chosen on the training window only.** Walk-forward by quarter:
   train on earlier quarters, score the next (2025 Q3, 2025 Q4, 2026 Q1).
   - All 19 candidates scored below the recalibrated price.
   - The recalibrated price itself scored below the raw price in all three
     folds.
   - So development already pointed to a fail. As the plan says, the best
     candidate was frozen anyway: gradient-boosted trees, learning rate 0.03,
     depth 2, 100 iterations.
3. **Frozen and pushed** (commit `d4addf7`, fingerprint in
   `reports/forecast_m.sha256`), then the holdout was scored once.

## What it means

- **24 hours before close, these prices are already about as well calibrated
  as 1,400 markets can show.** Even recalibration, which fixes the classic
  long-shot bias, added nothing. Trading measures did not help either. This
  matches Phase 0, D7 and Study 2: liquidity, staleness, spread and wallet
  concentration don't tell you which prices to correct.
- **This is a useful negative result.** It is the review's "can a model beat
  the consensus?" question, answered no, with a pre-registered,
  walk-forward design.
- **It supports the product pivot.** The value isn't a better probability
  than the market's. It is reporting the market's probability correctly:
  checking sentences, adding time and source stamps, and matching contracts.

## Exploratory (not part of the test)

- The model was too cautious. Its forecasts sat closer to 50% than the
  outcomes did: in the 80–90% band it said 84%, and 90% happened; at the low
  end it said 8%, and 6% happened. With a learning rate of 0.03 and 100
  iterations, the trees likely never moved far from the average. That would
  explain part of the loss to recalibration. It doesn't change the result:
  recalibration itself didn't beat the price.
- A different time anchor might give a different answer. The Polymarket
  preprint the review cited found the biggest calibration gaps **7 days**
  before close, in the lowest-volume markets. This study only looked 24 hours
  out. Testing the 7-day snapshot needs its own pre-registration.

## Limits

- The holdout's outcomes had been used before, in aggregate, in Phase 0. No
  model of this kind was ever fitted to them.
- 1,411 training markets is small. A larger training set might change the
  result.
- The forward check on January – March 2027 markets (plan §6) still runs after
  7 April 2027. Since this test failed, it can only confirm the fail.
