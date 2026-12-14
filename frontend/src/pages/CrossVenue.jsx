/**
 * Cross-venue: do Kalshi and Polymarket agree on the same question?
 *
 * Both exchanges list the same 2028 US political questions (who wins the
 * presidency, who wins each party's nomination). A recorder script takes a
 * snapshot of both order books for every candidate at the same moment, many
 * times over a few hours, and this page summarises how far apart they were.
 *
 * Data: public/data/cross_venue.json, written by
 *   python scripts/record_cross_venue.py --summarize   (repo root)
 * Shape:
 *   { example?, snapshots, pairs, hours, mean_abs_gap, crossed_share,
 *     gap_persistence_corr,
 *     by_price_band: [{ band, n, mean_abs_gap, p90_abs_gap, crossed_share,
 *                       k_spread, p_spread }],
 *     notes: [...] }
 * Gaps and spreads are probabilities (0.0046 = 0.46 percentage points).
 * Any number may be null (e.g. too few snapshots); it then shows as "–".
 * The shipped file is made-up example data ("example": true) and gets an
 * "example data" tag; the backend overwrites it with real numbers.
 *
 * Sections, in order: plain-words intro · headline numbers · chart of gap by
 * price band · table · notes. `CrossVenue` loads the file; `CrossVenueView`
 * only renders (that is what the tests use).
 */
import LoadState from '../components/LoadState.jsx';
import ExampleTag, { isExampleData } from '../components/ExampleTag.jsx';
import Stat from '../components/Stat.jsx';
import GapByBandChart, { bandLabel } from '../components/charts/GapByBandChart.jsx';
import { FILES, useJson } from '../lib/data.js';
import { gapPts, int, isNum, pct, stat } from '../lib/format.js';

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

  return (
    <div className="cross-venue">
      {/* ---------- Plain-words explanation ---------- */}
      <p className="lede">
        Kalshi and Polymarket both list the same political questions: who will win the 2028 US presidential election,
        and who will be each party’s nominee. We record both exchanges’ prices for every candidate{' '}
        <strong>at the same moment</strong>, many times over several hours, and measure how far apart they are. If
        prices were perfectly reliable, the two would almost always agree.{' '}
        {isExampleData(data) && <ExampleTag>example data, not real results</ExampleTag>}
      </p>
      <p className="lede">
        Some gap is expected, because each exchange has a <em>spread</em>: buyers bid a little below sellers’ asking
        price. The quotes are <strong>crossed</strong> when one exchange’s bid is above the other exchange’s ask, for
        example Kalshi buyers paying 17¢ while Polymarket sellers ask 16¢. That is a disagreement that neither
        exchange’s own spread explains.
      </p>

      {/* ---------- Headline numbers ---------- */}
      <div className="stat-row" data-testid="cross-stats">
        <Stat
          label="Snapshots"
          value={int(data.snapshots)}
          note={isNum(data.hours) ? `over ${stat(data.hours, 1)} hours` : null}
        />
        <Stat label="Candidates on both exchanges" value={int(data.pairs)} />
        <Stat label="Average gap" value={gapPts(data.mean_abs_gap)} note="between the two mid prices" />
        <Stat
          label="Quotes crossed"
          value={isNum(data.crossed_share) ? pct(data.crossed_share) : '–'}
          note="of candidate snapshots"
        />
        <Stat
          label="Gap persistence"
          value={stat(data.gap_persistence_corr, 2)}
          note="1 = gap lasts, 0 = noise"
        />
      </div>
      <p className="muted small section-intro">
        Gap persistence is the correlation between a candidate’s gap in one snapshot and in the next. Close to 1 means
        the same candidate stays mispriced the same way for a while (a lasting disagreement); close to 0 means the gaps
        are short-lived noise.
      </p>

      {/* ---------- Chart ---------- */}
      <section className="ev-section">
        <h2>Gap by price band</h2>
        <p className="muted section-intro">
          Candidates are grouped by how likely the market thinks they are. Bars show the average gap and the gap that 1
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
                  <th scope="col" className="num">Snapshots × candidates</th>
                  <th scope="col" className="num">Average gap</th>
                  <th scope="col" className="num">90th percentile gap</th>
                  <th scope="col" className="num">Crossed</th>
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
