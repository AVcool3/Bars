/**
 * Cross-venue: do Kalshi and Polymarket agree on the same question?
 *
 * Both exchanges list some of the same questions: politics (who wins the
 * 2028 presidency, who wins each party's nomination) and macro (the Fed's
 * January and March 2027 FOMC rate decisions). A recorder script takes a
 * snapshot of both order books for every matched outcome at the same moment,
 * many times over a few hours, and this page summarises how far apart they were.
 *
 * Data: public/data/cross_venue.json, written by
 *   python scripts/record_cross_venue.py --summarize   (repo root)
 * Shape:
 *   { example?, snapshots, pairs, hours, mean_abs_gap, crossed_share,
 *     crossed_2c_share?, gap_persistence_corr,
 *     by_category?: [{ category, n, mean_abs_gap, crossed_share, crossed_2c_share }],
 *     by_price_band: [{ band, n, mean_abs_gap, p90_abs_gap, crossed_share,
 *                       crossed_2c_share?, k_spread, p_spread }],
 *     notes: [...] }
 * crossed_2c_share = share of snapshots crossed by MORE than 2¢, i.e. by more
 * than Kalshi's trading fee, so a trader could actually profit after costs.
 * Fields marked ? come from newer backend versions; when absent, their
 * stat card / column / table is simply not shown.
 * Gaps and spreads are probabilities (0.0046 = 0.46 percentage points).
 * Any number may be null (e.g. too few snapshots); it then shows as "–".
 * The shipped file is made-up example data ("example": true) and gets an
 * "example data" tag; the backend overwrites it with real numbers.
 *
 * Sections, in order: plain-words intro · headline numbers · chart of gap by
 * price band · table by band · table by category (politics vs macro) · notes. `CrossVenue` loads the file; `CrossVenueView`
 * only renders (that is what the tests use).
 */
import LoadState from '../components/LoadState.jsx';
import ExampleTag, { isExampleData } from '../components/ExampleTag.jsx';
import Stat from '../components/Stat.jsx';
import GapByBandChart, { bandLabel } from '../components/charts/GapByBandChart.jsx';
import { FILES, useJson } from '../lib/data.js';
import { gapPts, int, isNum, pct, stat } from '../lib/format.js';

/** Longer names for the categories in by_category. Add new ones here. */
const CATEGORY_LABEL = {
  politics: 'Politics (2028 winner and nominees)',
  macro: 'Macro (Jan / Mar 2027 FOMC decisions)',
};

/**
 * Share as a percentage with one decimal below 10%, because the "beyond
 * fees" shares are often tiny: 0.0095 -> "0.9%", 0 -> "0%", 0.29 -> "29%".
 */
function pctFine(x) {
  if (!isNum(x)) return '–';
  if (x === 0) return '0%';
  const v = x * 100;
  return v < 10 ? `${v.toFixed(1)}%` : pct(x);
}

export default function CrossVenue() {
  const result = useJson(FILES.crossVenue);
  return (
    <section aria-labelledby="cross-title" data-ready={result.state !== 'loading' ? 'true' : undefined}>
      <h1 id="cross-title" className="page-title">
        Cross-venue: do two exchanges agree on the same question?
      </h1>
      {result.state === 'ok' ? (
        <CrossVenueView data={result.data} />
      ) : (
        <LoadState result={result} what="Cross-venue comparison" file="public/data/cross_venue.json" />
      )}
    </section>
  );
}

/** Pure renderer for a loaded cross_venue.json object. */
export function CrossVenueView({ data }) {
  if (!data || data.status === 'pending') {
    return <LoadState result={{ state: 'pending' }} what="Cross-venue comparison" />;
  }
  const bands = Array.isArray(data.by_price_band) ? data.by_price_band : [];
  const categories = Array.isArray(data.by_category) ? data.by_category : [];
  // newer files also report crossings larger than the ~2¢ fee
  const has2c = 'crossed_2c_share' in data;
  const bands2c = bands.some((b) => 'crossed_2c_share' in b);

  return (
    <div className="cross-venue">
      {/* ---------- Plain-words explanation ---------- */}
      <p className="lede">
        Kalshi and Polymarket both list some of the same questions. In <strong>politics</strong>: who will win the
        2028 US presidential election, and who will be each party’s nominee. In <strong>macro</strong>: what the Fed
        will decide at its January and March 2027 FOMC meetings. We record both exchanges’ prices for every matched
        outcome <strong>at the same moment</strong>, every 15 minutes over the recording window shown below, and measure how far apart they
        are. If prices were perfectly reliable, the two would almost always agree.{' '}
        {isExampleData(data) && <ExampleTag>example data, not real results</ExampleTag>}
      </p>
      <p className="lede">
        Some gap is expected, because each exchange has a <em>spread</em>: buyers bid a little below sellers’ asking
        price. The quotes are <strong>crossed</strong> when one exchange’s bid is above the other exchange’s ask, for
        example Kalshi buyers paying 17¢ while Polymarket sellers ask 16¢. That is a disagreement that neither
        exchange’s own spread explains. Most crossings are small, though: within Kalshi’s trading fee of about 1–2¢,
        so nobody could profit from them after costs. Crossings by <strong>more than 2¢</strong> are the ones that
        survive fees.
      </p>

      {/* ---------- Headline numbers ---------- */}
      <div className="stat-row" data-testid="cross-stats">
        <Stat
          label="Snapshots"
          value={int(data.snapshots)}
          note={isNum(data.hours) ? `over ${stat(data.hours, 1)} hours` : null}
        />
        <Stat label="Outcomes listed on both exchanges" value={int(data.pairs)} />
        <Stat label="Average gap" value={gapPts(data.mean_abs_gap)} note="between the two mid prices" />
        <Stat
          label="Quotes crossed"
          value={isNum(data.crossed_share) ? pct(data.crossed_share) : '–'}
          note="of outcome snapshots"
        />
        {has2c && (
          <Stat
            label="Crossed by more than 2¢ (beyond fees)"
            value={isNum(data.crossed_2c_share) ? pctFine(data.crossed_2c_share) : '–'}
            note="of outcome snapshots"
          />
        )}
        <Stat
          label="Gap persistence"
          value={stat(data.gap_persistence_corr, 2)}
          note="1 = gap lasts, 0 = noise"
        />
      </div>
      <p className="muted small section-intro">
        Gap persistence is the correlation between an outcome’s gap in one snapshot and in the next. Close to 1 means
        the same outcome stays mispriced the same way for a while (a lasting disagreement); close to 0 means the gaps
        are short-lived noise.
      </p>

      {/* ---------- Chart ---------- */}
      <section className="ev-section">
        <h2>Gap by price band</h2>
        <p className="muted section-intro">
          Outcomes are grouped by how likely the market thinks they are. Bars show the average gap and the gap that 1
          in 10 snapshots exceeds. The dashed line is the wider exchange’s typical bid-ask spread: bars well above it
          are disagreements the spread cannot explain.
        </p>
        <GapByBandChart bands={bands} />
      </section>

      {/* ---------- Table ---------- */}
      <section className="ev-section">
        <h2>The numbers</h2>
        {bands.length === 0 ? (
          <p className="muted">Not available.</p>
        ) : (
          <div className="table-wrap">
            <table data-testid="band-table">
              <thead>
                <tr>
                  <th scope="col">Price band</th>
                  <th scope="col" className="num">Snapshots × outcomes</th>
                  <th scope="col" className="num">Average gap</th>
                  <th scope="col" className="num">90th percentile gap</th>
                  <th scope="col" className="num">Crossed</th>
                  {bands2c && <th scope="col" className="num">Crossed by &gt;2¢</th>}
                  <th scope="col" className="num">Kalshi spread</th>
                  <th scope="col" className="num">Polymarket spread</th>
                </tr>
              </thead>
              <tbody>
                {bands.map((r, i) => (
                  <tr key={`${r.band}-${i}`}>
                    <td>{bandLabel(r.band)}</td>
                    <td className="num">{int(r.n)}</td>
                    <td className="num">{gapPts(r.mean_abs_gap)}</td>
                    <td className="num">{gapPts(r.p90_abs_gap)}</td>
                    <td className="num">{isNum(r.crossed_share) ? pct(r.crossed_share) : '–'}</td>
                    {bands2c && <td className="num">{pctFine(r.crossed_2c_share)}</td>}
                    <td className="num">{gapPts(r.k_spread)}</td>
                    <td className="num">{gapPts(r.p_spread)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="muted small">Spreads are medians over all snapshots in the band.</p>
      </section>

      {/* ---------- By category: politics vs macro ---------- */}
      {categories.length > 0 && (
        <section className="ev-section">
          <h2>Politics vs macro</h2>
          <div className="table-wrap">
            <table data-testid="category-table">
              <thead>
                <tr>
                  <th scope="col">Category</th>
                  <th scope="col" className="num">Snapshots × outcomes</th>
                  <th scope="col" className="num">Average gap</th>
                  <th scope="col" className="num">Crossed</th>
                  <th scope="col" className="num">Crossed by &gt;2¢ (beyond fees)</th>
                </tr>
              </thead>
              <tbody>
                {categories.map((r, i) => (
                  <tr key={`${r.category}-${i}`}>
                    {/* known categories get a hand-written label; unknown ones are capitalised by CSS */}
                    <td className={CATEGORY_LABEL[r.category] ? undefined : 'cap'}>
                      {CATEGORY_LABEL[r.category] ?? r.category ?? '–'}
                    </td>
                    <td className="num">{int(r.n)}</td>
                    <td className="num">{gapPts(r.mean_abs_gap)}</td>
                    <td className="num">{isNum(r.crossed_share) ? pct(r.crossed_share) : '–'}</td>
                    <td className="num">{pctFine(r.crossed_2c_share)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {Array.isArray(data.notes) && data.notes.length > 0 && (
        <ul className="notes">
          {data.notes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
