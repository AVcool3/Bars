# Testing: what is checked, why it matters, and how to run it

Error Bars makes one promise: *a grade and an error bar you can trust*. Every
test below protects a specific way that promise could silently break.

Run everything offline (about 3 minutes):

```bash
. .venv/bin/activate && python -m pytest
```

Live-network checks (venue APIs reachable and sane) are opt-in:

```bash
python -m pytest -m network
```

Frontend:

```bash
cd frontend && npm test && npm run build
```

## The tests that matter most for the whole project

| Risk | Test | File |
|---|---|---|
| **Look-ahead leakage**: a feature quietly uses trades after the snapshot, making the backtest look better than reality | Time-travel test: add fake *future* trades and candles; every feature must be unchanged | `tests/test_features.py` |
| **The pipeline can't find a real effect** (so a real-data "fail" would mean nothing) | Planted-effect test: synthetic markets where thin = noisier; H1, H1b, H3 must pass and every report field must exist | `tests/test_phase0_pipeline.py` |
| **Train/test contamination** | Split is by close time within each venue: every train market closes before every test market | `tests/test_phase0_pipeline.py` |
| **The frozen model doesn't transfer** | Train on one synthetic panel, save to JSON, reload, apply to a different panel: effect must still show | `tests/test_phase0_pipeline.py` |
| **Metric is mis-specified** | Excess Brier expectation equals `(p−q)(2p−1)`; noise of variance v gives ≈ 2v; price-matched gap recovers a known value | `tests/test_calibration.py` |
| **Error bars don't cover** | Conformal intervals reach their nominal coverage on exchangeable data; tiny groups give an honest infinite interval | `tests/test_conformal.py` |
| **Grade ordering is wrong** | On synthetic markets of known depth, grades order A > B > C > D in depth and accuracy; JSON round-trip identical | `tests/test_grade_synthetic.py` |
| **Options maths wrong** | Options-implied P(S>K) equals the call-spread finite difference *including* the skew term; monotone in strike | `tests/test_sources.py` |
| **Wrong contracts compared** | Different strike, settlement time or Fed outcome is refused; nearest single contract chosen; cent-level strike rounding ignored; ambiguous candidate names skipped | `tests/test_sources.py` |
| **API breaks the React badge** | Response has every key `<OddsBars>` reads; no NaN anywhere; deep market grades better and has a narrower bar than a thin one; 400/422/502 instead of crashes; works with no model | `tests/test_api.py` |
| **Manipulation fools the grade** | Simulated attacks (wash trading, spoofing, last-minute pushes) on a calibrated order-book simulator; checks cost and whether the grade moved | `tests/test_sim_*.py` |
| **Wash-ring detection** | Union-find over maker/taker pairs finds planted rings and ignores hub wallets | `tests/test_wallets.py` |

## Statistical tests on real data (not unit tests)

The real-data results live in `reports/PHASE0.md`. Rules are fixed in advance in
`docs/PREREGISTRATION.md`; any change after seeing data is listed there as a
deviation (D1, D2, ...). Each hypothesis reports:

* estimate and 95% cluster-bootstrap CI (resampling whole events)
* **smallest detectable effect** (MDE ≈ 2.8 × standard error): if a test fails
  with an MDE larger than any plausible effect, the honest reading is
  "not enough data yet", not "the grade doesn't work"
* a permutation test (grades shuffled within venue) as a second, assumption-light check

### Third test of the frozen grade: 2025 history extension (D7)

`scripts/run_extension2025.py` refuses to run unless `models/grade_v0.json` matches the
fingerprint in `reports/grade_v0.sha256`, so nothing can be refit by accident. It pools the
2025 markets with the original test set and reports H1/H1b/H1c/H2 (pooled, 2025 alone and
original) plus 90% interval coverage. `tests/test_extension.py` checks that the frozen grade
reproduces the original H1 exactly, that overlapping markets are dropped, that only politics and
macro are used, and that a planted effect is detected. Result: `reports/EXTENSION2025.md` (fail,
with enough power this time: MDE 0.053). `scripts/explore_extension2025.py` is the exploratory
follow-up and is labelled as such.

## What is NOT tested yet (known gaps)

* Live order-book depth features: history of books does not exist publicly; the recorders build it going forward.
* Polymarket ↔ Kalshi matching beyond the reviewed 2028 table (needs more reviewed rows).
* CME FedWatch bar (blocked from this environment).
* Load testing of the API (single process, 60 s cache).
