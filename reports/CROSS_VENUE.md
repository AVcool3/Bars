# Cross-venue disagreement: Kalshi vs Polymarket, same political questions

6 snapshots over 1.16 h, 108 candidate pairs (politics: 2028 winner and both nominations; macro: Jan and Mar 2027 FOMC decisions).

* Mean absolute gap between venues: **0.0041** (probability points / 100)
* Share of snapshots where the venues' quotes **cross** (bid on one > ask on the other): **52.9%**; by more than 2¢ (beyond fees): **0.9%**
* Gap persistence (corr. of gap with next snapshot's gap): 1.00

| Price band | n | mean abs gap | 90th pct gap | crossed | Kalshi spread | Polymarket spread |
|---|---|---|---|---|---|---|
| <2% | 427 | 0.0023 | 0.0060 | 44.7% | 0.001 | 0.001 |
| 2-10% | 152 | 0.0065 | 0.0125 | 77.6% | 0.001 | 0.001 |
| 10-30% | 35 | 0.0086 | 0.0175 | 45.7% | 0.010 | 0.001 |
| >30% | 21 | 0.0161 | 0.0265 | 52.4% | 0.010 | 0.010 |

| Category | n | mean abs gap | crossed | crossed > 2¢ |
|---|---|---|---|---|
| macro | 38 | 0.0084 | 36.8% | 0.0% |
| politics | 597 | 0.0039 | 53.9% | 1.0% |

* Gap = Kalshi mid - Polymarket mid for the same candidate at the same moment.
* Crossed = one venue's bid above the other's ask (a disagreement neither spread explains).
* Crossed > 2c = crossed by more than Kalshi's fee, i.e. after costs.
* Aggregates only; raw snapshots stay in data/recordings (git-ignored).
