# Error Bars

**How much should you trust a prediction-market price?**

Error Bars attaches a **reliability grade (A–D)** and **error bars** to any
Kalshi, Polymarket or Gemini price, and shows what *independent* sources say
about the same question: the other venue, and options markets where they exist.

```
Fed hikes 25 bps in January 2027?        Kalshi 75.5¢   grade B   90% band 0.66–0.82
  ├─ Polymarket (same outcome)           77.5¢
  └─ consensus 76¢ · disagreement LOW
```

One API call, one React component:

```bash
curl "localhost:8000/v1/reliability?venue=kalshi&id=KXFEDDECISION-27JAN-H25"
```

```jsx
<OddsBars data={reliability} />
```

## Why

Prediction-market odds are now shown in search results and news articles,
and they feed into AI agents' decisions. A 58% from a $5M market and a 58% from a market
with $200 of trades look identical. Error Bars makes the difference visible,
and it is tested on resolved markets against a pre-registered plan.

## What's here

| Part | Where | Status |
|---|---|---|
| Pre-registered backtest (does the grade predict accuracy?) | `docs/PREREGISTRATION.md`, `bars/phase0.py`, `reports/PHASE0.md` | engine + tests done; real-data run in `reports/` |
| Second out-of-sample check: 2024 US election | `scripts/*election2024.py` | frozen-grade evaluation |
| Grade + calibrated error bars | `bars/grade.py`, `bars/metrics/conformal.py` | done |
| Multi-source bars: other venue, Deribit options-implied | `bars/sources/` | politics (2028 winner, nominees), macro (FOMC), crypto thresholds |
| Cross-venue disagreement recorder | `scripts/record_cross_venue.py`, `reports/CROSS_VENUE.md` | records every 15 min; run it on your own computer with [`scripts/autostart/`](scripts/autostart/README.md) |
| HTTP API | `bars/api/app.py` | `/v1/reliability`, `/v1/evidence`, `/v1/health` |
| React frontend | `frontend/` | badge, evidence dashboard, cross-venue, attack lab |
| Attack lab (simulation only) | `bars/sim/` | scripted + learning attackers vs the grade |

## Run it

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e .
python -m pytest                                    # offline tests (~3 min)
uvicorn bars.api.app:app --port 8000                # API
cd frontend && npm install && VITE_API_URL=http://localhost:8000 npm run dev
```

Reproduce the backtest (downloads stay in git-ignored `data/`):

```bash
python scripts/download_kalshi.py
python scripts/sample_kalshi_politics.py
python scripts/download_polymarket.py
python scripts/run_phase0.py
python scripts/download_election2024.py
python scripts/run_election2024.py
```

## Read next

* `MORNING-REPORT.md`: what happened in the overnight build and what the results say
* `docs/TESTING.md`: every test, and the failure it protects against
* `docs/PREREGISTRATION.md`: the rules, fixed before any data was seen, plus listed deviations
* `docs/PREREG_CROSSVENUE.md`: Study 2, the cross-venue agreement grade (XV1), registered before its data; frozen code in `bars/grade_xv.py`
* `docs/DATA_POLICY.md`: what venue data may and may not be committed
* `RUNLOG.md`: timestamped decisions
