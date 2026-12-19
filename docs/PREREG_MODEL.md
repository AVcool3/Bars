# Pre-registration: a trained model that adjusts market prices (Study 3)

Written and pushed on 2026-12-18, **before any model is trained or fitted**.
Change log at the bottom; nothing above it is edited after results exist.

## 0. The question

Phase 0, D7 and Study 2 asked whether a *grade* says which prices to trust.
None passed. The outside review proposed a sharper test: can a model trained
on past markets turn a market's price into a **better probability**, judged on
markets it never saw?

> Does a model trained on 2025 – Q1 2026 markets give lower Brier scores than
> the market price on April – December 2026 markets, **and** lower than a simple
> recalibration of the price?

The second bar matters. Prediction markets have a well-known long-shot bias, and
a model that only learns "pull 10% prices down a bit" would beat the raw price
without learning anything from trading activity. Recalibration captures that
alone, so the model must beat it too.

## 1. Data (already collected; no new downloads)

- One row per resolved market, snapshot `s` = 24 h before the scheduled close,
  built by `bars/phase0.py` (`data/ext2025_dataset.parquet`,
  `data/phase0_dataset.parquet`).
- Kept: Phase 0's pre-registered filter (`eligible`: price at `s` between 5%
  and 95%, at least 5 trades in the 7 days before `s`), and only categories
  politics and macro (the training window has no "other").
- **Training window:** markets closing 1 Jan 2025 – 31 Mar 2026 (1,411
  markets, 265 close days).
- **Holdout:** markets closing 1 Apr – 10 Dec 2026 (1,500 markets, 216 close
  days).
- **Disclosed:** the holdout's outcomes were used before, in Phase 0's
  grade test (as aggregates by grade). No model of this kind has ever been
  fitted or scored on them. A clean forward check is in §6.

## 2. What the model may use

Only values known at `s`:

`logit(price)`, venue, category, `log_dollar_volume`, `log_trades`,
`log_staleness`, `log_amihud`, `roll_spread`, `quoted_spread`, `volatility`,
`thin_hours_share`, `weekend_share`, `concentration`, `top5_wallet_share`,
`washlike_share`, `log1p(unique_wallets)`, `dist_from_half`,
`final_hour_share`, `last_vs_vwap`, `new_wallet_share`.

Never used: `y` (the outcome), `price_next` and `volume_lifetime` (include
trading after `s`), `actual_close` and `closed_early` (known only after `s`),
ticker and event ids. A test checks that this list is what the code uses.

Missing values (for example wallet features on Kalshi) are left as missing for
the tree model, and filled with the training median plus a missing-indicator
column for the linear model.

## 3. Forecasts compared

- **B0, market:** the price at `s`.
- **B1, recalibrated market:** logistic regression of `y` on `logit(price)`,
  fitted on the training window only.
- **M, the model:** chosen in §4 from two pre-listed families:
  - gradient-boosted trees (scikit-learn `HistGradientBoostingClassifier`),
    grid: learning rate {0.03, 0.1} × max depth {2, 3} × iterations
    {100, 300} × L2 {0, 1}, min samples per leaf 50, seed 0;
  - L2 logistic regression on the standardized features, C ∈ {0.01, 0.1, 1}.

## 4. Choosing M (training window only)

Walk-forward by calendar quarter inside the training window: train on every
earlier quarter, score the next. Three folds: test 2025 Q3, 2025 Q4, and
2026 Q1 (with the 9 markets closing 1 April 2026 included).

Each candidate's score is its Brier gain over B1, averaged over the three
folds. B1 is refitted in each fold on the same training rows. The best
candidate is M. If no candidate beats B1 on average, M is still the best
candidate, and that fact is reported.

M is then refitted on the whole training window. The fitted model, its
settings and the code are fingerprinted (sha256) and pushed **before** the
holdout is scored.

## 5. The test (run once)

Per market *i*: BS(f) = (f_i − y_i)².

- **H1 (primary):** ΔBS_recal = mean[BS(B1) − BS(M)] > 0
- **H2 (primary):** ΔBS_market = mean[BS(B0) − BS(M)] > 0

95% confidence intervals: percentile bootstrap, resampling close days (all
markets closing the same day together), 5,000 draws, seed 0.

**Pass:** both lower bounds above 0. Anything else is a fail, reported as
such. Also reported, but not deciding: log loss, results by venue and
category, a calibration table, and which features M leans on most.

The script refuses to score the holdout a second time.

## 6. Forward check (later)

The same frozen M, B1 and code are scored on politics and macro markets
closing 1 Jan – 31 Mar 2027. That data is downloaded after 7 April 2027 with
the same pipeline. Nobody has seen those outcomes. A pass in §5 that fails
here is reported as not confirmed.

## 7. Known limits, stated in advance

- 1,411 training markets is small for a tree model. A regularized linear
  model may win §4 for that reason.
- The holdout's outcomes have been seen before, in aggregate (§1).
- A pass means the model adjusts prices better *on average*. It does not mean
  any single adjusted price is "the truth" (the review's coin-flip point
  still applies).
- Markets on the same day share news. The day bootstrap allows for that.
  Markets within one event (for example the buckets of one Fed meeting) are
  not independent either; the day clusters contain them.

## Change log

(none yet)

**2026-12-18, after the walk-forward (§4), before the holdout.** Every one of
the 19 candidates scored below B1 on average (best: trees, learning rate 0.03,
depth 2, 100 iterations, L2 1; mean Brier gain vs B1 −0.0045, vs the market
−0.0087). B1 itself scored below the raw market price in all three folds
(−0.0040, −0.0084, −0.0001). As §4 says, M is still the best candidate. It is
refitted on the whole training window, frozen (`reports/forecast_m.sha256`)
and pushed before the holdout is scored. Based on development, the expected
result is a fail.

**2026-12-18, holdout scored once.** Result: **fail**. H1 (vs recalibrated
price) −0.0023, CI −0.0040 to −0.0001; H2 (vs market) −0.0024, CI −0.0045 to
+0.0002. Brier: market 0.1461, recalibrated 0.1462, model 0.1484. Write-up:
`reports/FORECAST_MODEL.md`.
