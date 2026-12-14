# Cross-venue disagreement: Kalshi vs Polymarket, same political questions

14 snapshots over 14.14 h, 108 candidate pairs (politics: 2028 winner and both nominations; macro: Jan and Mar 2027 FOMC decisions).

* Mean absolute gap between venues: **0.0041** (probability points / 100)
* Share of snapshots where the venues' quotes **cross** (bid on one > ask on the other): **52.1%**; by more than 2¢ (beyond fees): **1.0%**
* Gap persistence (corr. of gap with next snapshot's gap): 0.98

| Price band | n | mean abs gap | 90th pct gap | crossed | Kalshi spread | Polymarket spread |
|---|---|---|---|---|---|---|
| <2% | 987 | 0.0023 | 0.0060 | 44.7% | 0.001 | 0.001 |
| 2-10% | 360 | 0.0060 | 0.0115 | 73.1% | 0.001 | 0.001 |
| 10-30% | 83 | 0.0093 | 0.0185 | 44.6% | 0.010 | 0.001 |
| >30% | 53 | 0.0166 | 0.0265 | 60.4% | 0.010 | 0.010 |

| Category | n | mean abs gap | crossed | crossed > 2¢ |
|---|---|---|---|---|
| macro | 102 | 0.0088 | 39.2% | 1.0% |
| politics | 1381 | 0.0038 | 53.1% | 1.0% |

* Gap = Kalshi mid - Polymarket mid for the same candidate at the same moment.
* Crossed = one venue's bid above the other's ask (a disagreement neither spread explains).
* Crossed > 2c = crossed by more than Kalshi's fee, i.e. after costs.
* Aggregates only; raw snapshots stay in data/recordings (git-ignored).
