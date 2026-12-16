# Study 2 (XV1, cross-venue agreement): results

Pre-registered in `docs/PREREG_CROSSVENUE.md`. Every test below was run once.
Positive = works in the claimed direction. CI = 95% day-clustered bootstrap.
MDE = smallest effect the test could reliably detect.

## Decision

* **Letter:** INCONCLUSIVE: H1 did not pass and could not detect a 0.02 effect. The letter decision passes to the prospective test; the site shows the gap without a letter.
* **Bar width:** Not passed: bar width is not changed by disagreement.

Pairs scored: **111** over **39** independent days. Cut-offs (points of disagreement): [1.0, 2.0, 5.0]. Letters: {'A': 34, 'B': 25, 'C': 28, 'D': 24}.

Left out under rule X5: {'eligible_pairs': 112, 'no_clean_result': 0, 'settled_differently': 1}.

## Tests

| Test | Role | Estimate | 95% CI | MDE | Passed | Pairs / days |
|---|---|---|---|---|---|---|
| H1 | **primary: decides the letter** | 0.04461 | [-0.09454, 0.13852] | 0.16299 | no | 111 / 39 |
| H6 | **decides bar width** | 0.00533 | [-0.00091, 0.01185] | 0.01139 | no | 111 / 39 |
| H1s | rank correlation | 0.09068 | [-0.12731, 0.27648] | 0.28894 | no | 111 / 39 |
| H1e | excess Brier | 0.05089 | [-0.09822, 0.13236] | 0.1668 | no | 111 / 39 |
| H2 | beats volume grade? | 0.07682 | [-0.08054, 0.27527] | 0.26513 | no | 111 / 39 |
| H1v | per venue | 0.01797 | [-0.10315, 0.12721] | 0.15997 | no | 222 / 39 |
| H1v_minus_floor | per venue minus arithmetic floor | 0.00962 | [-0.11056, 0.11811] | 0.15949 | no | 222 / 39 |
| H3 | busier venue more right? | 0.02982 | [-0.00968, 0.05578] | 0.05025 | no | 110 / 27 |
| H5 | gap > 2 pts (fees) | 0.07131 | [-0.08169, 0.16536] | 0.17549 | no | 111 / 39 |

H1v arithmetic floor (built in, not evidence): 0.00834

## Sensitivity checks (cannot rescue a failed H1)

| Variant | H1 estimate | H1 CI | H6 estimate | H6 CI | Pairs / days |
|---|---|---|---|---|---|
| plain_average | 0.05935 | [-0.12734, 0.16563] | 0.00272 | [-0.00032, 0.00679] | 111 / 39 |
| stale_le_6h | -0.00752 | [-0.17518, 0.22232] | -0.00121 | [-0.00265, 0.0134] | 83 / 25 |
| drop_busiest_day | 0.00126 | [-0.15493, 0.06383] | 0.0 | [-0.0007, 0.00967] | 82 / 38 |
| politics | 0.03602 | [-0.10442, 0.13121] | 0.00542 | [-0.00093, 0.01274] | 109 / 38 |
| macro | None | [None, None] | None | [None, None] | 2 / 1 |
| drop_d_over_20pts | 0.01251 | [-0.11678, 0.09506] | -0.00095 | [-0.00191, 0.00303] | 108 / 39 |

## Pairs the two venues settled differently

Left out of every test (X5); listed because it is evidence about matching difficulty.

* `KXINAUG-25-BG|0x208af01cb24712bc18c8ba0a387d34b3c210f431641061c760ff4394213f6d89`

## Fingerprints

```
{
  "grade_code_sha256": "285370a927224394777c9b2969513833b9f5673ec22db7e63bf1aa290e5361a2",
  "model_sha256": "e4aa71a675d90fe06638f53f9b217384c51ffee653c468033334781efb4c3a2f",
  "runner_sha256": "edf30444094f1590d91559a32f9c0cc4beafc02231047814babda0e649d30b75"
}
```

## Errata (added after the run, 2026-12-16)

An outside review found two problems in the analysis. Neither changes the decisions above.

1. **H3 bootstrap dropped pairs on repeated days.** `more_liquid_gap` counts a pair only when it appears in exactly 2 rows. A day drawn twice by the bootstrap puts its pairs in 4 rows, so they were skipped instead of counted twice. Re-run with unique pair ids per drawn day (`scripts/xv_erratum_h3.py`, same 5,000 draws and seed): **H3 +0.030, 95% CI +0.001 to +0.049**. The corrected interval excludes zero, but this is a post-hoc fix to a secondary test over 27 days: a lead for the prospective test, not a finding. H1v − floor (same issue): +0.010, CI −0.111 to +0.117, unchanged in substance.
2. **H1's 10%-wide price bins.** Inside one bin, a group priced at 19% has a larger expected Brier than one at 11% even if both are perfectly calibrated, so `price_matched_gap` can show a gap with no miscalibration. This should have been pre-registered as a supplementary analysis, and it can't be now because outcomes are already joined. H1e (excess Brier, which adjusts for each price continuously) gives +0.051, CI −0.098 to +0.132: similar estimate, also inconclusive. Future studies use continuous price adjustment.
