# Data policy

* **Kalshi.** The Developer Agreement (v1.1, see Market-MakingTests-Hone
  `docs/KALSHI_DATA.md`) limits storing API data to facilitating your own
  trading and forbids sharing it without written permission. So raw Kalshi
  trades and candles live only in `data/` (git-ignored). Committed reports
  contain **aggregate statistics only** (counts, means, confidence intervals),
  no prices or trades. Before publishing anything Kalshi-derived outside this
  private repo, get Kalshi's written authorization.
* **Polymarket.** Trades are public on the Polygon blockchain and served by a
  no-auth API. Raw data is still kept in `data/` to keep the repo small.
  Small order-book recordings may be committed under `recordings/`.
* **Gemini, Deribit.** Public market-data endpoints, used live only.
* Never run downloaders or recorders on GitHub-hosted Actions runners; CI
  runs only offline tests on synthetic fixtures.
