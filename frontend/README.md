# Error Bars: frontend

A static React site (Vite + React 18, plain CSS, hand-written SVG charts) that
checks prediction-market numbers before you publish or act on them: verify a
sentence about a market, and see a market's price, next-day range, liquidity
tier, past-market comparison and other venues. It reads JSON files and needs no
server-side code.

## Run it

```bash
cd frontend
npm install          # once
npm run dev          # http://localhost:5173 (hot reload)
npm test             # Vitest + Testing Library (jsdom)
npm run build        # production build -> dist/
npm run preview      # serve dist/ at http://localhost:4173
npm run screenshots  # full-page PNGs of every page -> screenshots/
```

`npm run screenshots` uses the **globally installed** `playwright` package and
its Chromium, not a project dependency. If `dist/` is missing it builds first,
starts `vite preview` on a free port, and writes PNGs at deviceScaleFactor 2:
`home`, `evidence`, `cross-venue`, `attacks`, `method`, plus `home-dark`, `evidence-dark` and
`home-mobile`. To add a shot, add a row to `SHOTS` in `scripts/screenshots.mjs`.

## Live API box (Home page)

The "Live: look up a market" box on the Home page asks the running backend for
one market (`GET /v1/reliability?venue=…&id=…`) and draws it with `<OddsBars>`.
It only works when `VITE_API_URL` is set; otherwise it shows a one-line how-to:

```bash
uvicorn bars.api.app:app --port 8000                 # repo root
VITE_API_URL=http://localhost:8000 npm run dev       # frontend/
```

The hook is `useReliability(venue, id, { refreshMs })` in `src/lib/live.js`
(never throws; returns `loading` / `ok` / `missing` like `useJson`). The form's
starting market is `DEFAULT_QUERY` in `src/components/LiveBox.jsx`.

## Where things live

```
index.html                     page shell
vite.config.js                 Vite + Vitest config (base './', jsdom tests)
public/data/                   the JSON the site reads (example fixtures for now)
  examples.json                Home page markets          { example, markets: [RELIABILITY] }
  verify_examples.json         Verify page examples       { example, examples: [{ request, response: VERIFY RESULT }] }
  phase0_results.json          Evidence page backtest     { status, hypotheses, by_grade, ... }
  attacks.json                 Attack lab simulations     { status, attacks: [...], notes }
  cross_venue.json             Cross-venue page           { example, snapshots, pairs, by_price_band, ... }
  (election2024.json)          optional Evidence section  not shipped; section hidden when absent
src/
  main.jsx                     mounts <App>, loads styles.css
  App.jsx                      header, tabs, hash routing (#/verify, #/evidence, #/cross-venue, #/attacks, #/method)
  styles.css                   ALL styles; colour tokens at the top
  lib/
    data.js                    loadJson() + useJson() hook: ok / pending / missing
    live.js                    useReliability() hook for the live API (VITE_API_URL)
    verify.js                  postVerify() for POST /v1/verify, buildVerifyRequest()
    format.js                  pct(), rangeText(), pointsText(), safeInterval() (clamping), dollars()... (no "±" helper on purpose)
    grades.js                  liquidity-tier order, labels, gradeColor()
  components/
    OddsBars.jsx               the forest-plot card + <OddsBadge> (inline "62% · next day 52–68% · Liquidity B")
    GradeBadge.jsx             A–D liquidity-tier badge (descriptive, not an accuracy score)
    ClaimCheck.jsx             one verified sentence: verdict, checks, quote, other venues, suggested text
    DisagreementBadge.jsx      low / medium / high pill
    ExampleTag.jsx             "example data" pill + isExampleData()
    LoadState.jsx              loading / "results not yet computed" panels
    LiveBox.jsx                Home page live lookup form + <OddsBars>
    Stat.jsx                   big-number stat card (Attack lab, Cross-venue)
    charts/
      scale.js                 linear/log scales and nice ticks
      ExcessBrierChart.jsx     bars by grade with CI whiskers (grade v0 vs volume-only)
      ReliabilityDiagram.jsx   predicted vs observed, one panel per grade
      PermutationHistogram.jsx null distribution + observed line + 95th percentile
      CostDepthChart.jsx       attack cost per point vs market depth (log-log)
      CiStrip.jsx              tiny estimate + CI strip for table cells
      GapByBandChart.jsx       Kalshi vs Polymarket gap by price band (mean, p90, spread line)
  pages/
    Home.jsx  Verify.jsx  Evidence.jsx  CrossVenue.jsx  AttackLab.jsx  Method.jsx
  __tests__/                   Vitest tests (OddsBars, Evidence, CrossVenue, AttackLab, live hook, data loader)
    fixtures/                  EXAMPLE data the page tests use (never public/data/, which holds real results)
    realData.test.js           contract check of the real public/data files (strict JSON, finite numbers, keys)
    realPages.test.jsx         renders each page with the real files: no crash, no NaN
scripts/screenshots.mjs        Playwright screenshot script
screenshots/                   committed PNGs of every page
```

Every component file starts with a comment that says what it shows and where
its data comes from.

## Swapping the example fixtures for real data

The three files in `public/data/` are **made-up example data**. The UI marks
them with an "example data" tag because `examples.json` has `"example": true`
and the other two have `"status": "example"`.

1. **Phase 0 results**: have the backtest write `public/data/phase0_results.json`
   in the same shape with `"status": "final"`. While it is running it can write
   `{"status": "pending"}` and the page shows "results not yet computed". If the
   file is missing the page shows the same panel.
2. **Attack lab**: same for `public/data/attacks.json` (`"status": "final"`).
   **Cross-venue**: `scripts/record_cross_venue.py --summarize` writes
   `reports/cross_venue.json`; copy it over `public/data/cross_venue.json`
   (it has no `"example": true`, so the tag disappears). **2024 election**:
   copy `reports/election2024.json` to `public/data/election2024.json` and the
   Evidence page adds a "Second check" section. Phase 0 hypotheses with an
   `mde` field get a "smallest detectable effect" line automatically.
3. **Home markets**: write `examples.json` as `{"markets": [RELIABILITY, ...]}`
   (each item is exactly what the API's `/v1/reliability` returns). Leave out
   `"example": true` and the tags disappear.
4. **Load from elsewhere** (e.g. the API serving the same files): build with
   `VITE_DATA_BASE=https://host/path/ npm run build`. File names are in
   `FILES` in `src/lib/data.js`.

The Python side can also copy its outputs straight into `dist/data/` after a
build; no rebuild is needed because the files are fetched at runtime.

## Changing the look

- **Colours**: the `:root` block at the top of `src/styles.css`. Each light-mode
  value has a matching dark-mode value in the `@media (prefers-color-scheme: dark)`
  block right below it, so change both.
  - Grades: `--grade-A` … `--grade-D` (fills), and `--grade-A-ink` … for the
    letter printed on the badge. The defaults were checked for colour-blind
    separation; grades always print their letter as well, so colour is never
    the only cue.
  - Chart series: `--series-grade` (blue), `--series-baseline` (grey),
    `--series-null` (permutation histogram).
  - Pass/fail, caught/missed, disagreement: `--status-good`, `--status-warning`,
    `--status-critical` (+ `-bg` tints).
- **OddsBars axis**: `AXIS_TICKS` in `src/components/OddsBars.jsx` (gridlines
  and labels, as probabilities). Row height and bar thickness are `TRACK_H` and
  `BAR_H` there; column widths are `.odds-row { grid-template-columns }` in
  `styles.css`. The track uses percent coordinates, so it stretches to any width.
- **Chart sizes**: each chart has `W`, `H` and margins `M` at the top of its
  file. Charts use a fixed `viewBox` and scale to the container width.
- **Pages/tabs**: `PAGES` in `src/App.jsx`.
- **Method text**: edit `src/pages/Method.jsx` directly.

## Data contracts (short form)

RELIABILITY (one market, used by `<OddsBars market={...}>`):
`market{venue,id,title,close_time,category}`, `price`,
`grade` (A–D liquidity tier, descriptive only, or `null` = not enough trading data),
`grade_meaning` (text), `score`,
`historical_frequency{observed,interval[lo,hi],n,pooled,note}` (how past markets at
about this price resolved; shown as a sentence, never as a bar),
`move_interval_24h[lo,hi]` (next-day range, drawn on the market's own row),
`features{dollar_volume,n_trades,hours_since_last_trade,amihud,roll_spread,quoted_spread,top5_wallet_share,washlike_share,thin_hours_share}`
(`dollar_volume` and `n_trades` cover 7 days),
`sources[{name,kind,price,interval,grade,weight,note}]` (the market itself first;
weights are equal, 1/n),
`consensus{price,method,n_sources}` (equal-weight log-odds pool),
`disagreement{value,level,measure:"range"}` (max − min of source prices; low ≤ 2
points, medium ≤ 5, high > 5), `as_of`, `warnings[]`.
Any of these may be `null`; `consensus` and `disagreement` are `null` for
single-source markets. Values outside [0, 1] are clamped onto the axis. The
first source's own `interval` is ignored: its bar is always `move_interval_24h`.

VERIFY RESULT (body of `POST /v1/verify`, used by `<ClaimCheck result={...}>`):
`verdict` (`ok` | `needs_correction` | `cannot_verify`), `headline`,
`checks[{id,label,status: pass|warn|fail|unknown,detail}]`,
`market{venue,id,title,rules,status,close_time,url}`,
`quote{last,bid,ask,mid,last_trade_age_hours,as_of}`,
`cross_venue[{venue,id,title,price,equivalence: exact|unconfirmed|different,reasons[]}]`,
`suggested_text`, `as_of`. The request is
`{claim?, venue, market_id, stated_probability?, stated_as_of?}`.

The other files follow the shapes of the example fixtures in
`src/__tests__/fixtures/`. Page tests only use those fixtures, so new real
results never break them. `src/__tests__/realData.test.js` and
`realPages.test.jsx` check whatever is currently in `public/data/`: strict JSON
(NaN must be written as `null`), every number finite, the required keys
present, and every page renders it without "NaN". So running `npm test` after
the backend writes new files is a quick contract check.
