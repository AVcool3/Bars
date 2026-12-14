/**
 * GapByBandChart: how far apart Kalshi and Polymarket price the same
 * candidate, grouped by how likely the candidate is (the "price band").
 *
 * Data: `by_price_band` from public/data/cross_venue.json, a list of
 *   { band: "<2%" | "2-10%" | "10-30%" | ">30%", n, mean_abs_gap, p90_abs_gap,
 *     crossed_share, k_spread, p_spread }
 * All gaps and spreads are probabilities (0.0046 = 0.46 percentage points);
 * the chart labels them in percentage points.
 *
 * What is drawn, per band (left to right in the order the file lists them):
 *   - dark blue bar  = mean absolute gap (the typical disagreement)
 *   - light blue bar = 90th percentile gap (1 in 10 snapshots is worse than this)
 *   - dashed line    = the wider of the two venues' median bid-ask spreads.
 *     Gaps well above this line cannot be explained by "it's just the spread".
 *
 * Layout: fixed viewBox (W x H) scaled to the container width by CSS, like
 * the Evidence charts. Change W/H/margins below. Colours are CSS variables
 * (--series-grade for the mean, --series-p90 for the 90th percentile) in
 * styles.css. Exact numbers are in the table under the chart.
 */
import { gapPts, int, isNum } from '../../lib/format.js';
import { barPath, Legend } from './ExcessBrierChart.jsx';
import { linearScale, niceDomain, niceTicks } from './scale.js';

const W = 640;
const H = 290;
const M = { top: 16, right: 16, bottom: 56, left: 56 }; // room for band + n labels
const BAR_W = 24; // bars at most 24 px thick, same as the other charts
const GAP = 2; // px between the two bars of a group

/** The two bar series, in drawing order. */
const SERIES = [
  { key: 'mean_abs_gap', label: 'Mean gap', className: 'series-grade' },
  { key: 'p90_abs_gap', label: '90th percentile gap', className: 'series-p90' },
];
/** Legend entry for the dashed spread line (no bar of its own). */
const SPREAD_LEGEND = { label: 'Wider venue’s median bid-ask spread', className: 'swatch-dash' };

/** "2-10%" -> "2–10%" (typographic en dash) for display. */
export function bandLabel(band) {
  return String(band ?? '?').replace('-', '–');
}

/** The spread line for one band: the wider of the two venues' median spreads, or null. */
export function widerSpread(row) {
  const s = [row?.k_spread, row?.p_spread].filter(isNum);
  return s.length ? Math.max(...s) : null;
}

export default function GapByBandChart({ bands }) {
  const rows = Array.isArray(bands) ? bands : [];
  if (rows.length === 0) return <p className="muted">No price bands to show yet.</p>;

  // y domain: from 0 up to the largest value we draw, rounded up to a nice tick.
  const values = rows.flatMap((r) => [r.mean_abs_gap, r.p90_abs_gap, widerSpread(r)]).filter(isNum);
  const [, yMax] = niceDomain(0, Math.max(...values, 0.001), 5);
  const y = linearScale([0, yMax], [H - M.bottom, M.top]);
  const ticks = niceTicks(0, yMax, 5);

  // one equal-width band per price band along x
  const plotW = W - M.left - M.right;
  const band = plotW / rows.length;
  const groupW = SERIES.length * BAR_W + (SERIES.length - 1) * GAP;

  return (
    <figure className="chart">
      <Legend items={[...SERIES, SPREAD_LEGEND]} />
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" role="img" aria-labelledby="gap-title gap-desc">
        <title id="gap-title">Gap between Kalshi and Polymarket by price band</title>
        <desc id="gap-desc">
          For each price band, the mean and 90th-percentile absolute gap between the two venues’ mid prices, in
          percentage points, with a dashed line at the wider venue’s median bid-ask spread.
        </desc>

        {/* horizontal gridlines + y tick labels (in percentage points) */}
        {ticks.map((t) => (
          <g key={t}>
            <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className={t === 0 ? 'axis-zero' : 'grid'} />
            <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tick">
              {/* Number(...) strips trailing zeros: 0.50 -> "0.5" */}
              {Number((t * 100).toFixed(2))}
            </text>
          </g>
        ))}
        <text
          className="axis-title"
          transform={`translate(14 ${(M.top + H - M.bottom) / 2}) rotate(-90)`}
          textAnchor="middle"
        >
          Gap (percentage points)
        </text>
        <text x={M.left + plotW / 2} y={H - 4} textAnchor="middle" className="axis-title">
          Price band (average of the two venues’ prices)
        </text>

        {rows.map((r, i) => {
          const cx = M.left + band * i + band / 2;
          const spread = widerSpread(r);
          return (
            <g key={`${r.band}-${i}`} data-testid="band-group">
              {/* band name and sample size under the bars */}
              <text x={cx} y={H - M.bottom + 18} textAnchor="middle" className="tick tick-strong">
                {bandLabel(r.band)}
              </text>
              <text x={cx} y={H - M.bottom + 32} textAnchor="middle" className="tick">
                n = {int(r.n)}
              </text>

              {SERIES.map((s, si) => {
                const v = r[s.key];
                if (!isNum(v)) return null; // missing value: leave a gap, never draw NaN
                const bx = cx - groupW / 2 + si * (BAR_W + GAP);
                const h = Math.max(y(0) - y(v), 1); // at least 1 px so a tiny gap is visible
                const tip = `${bandLabel(r.band)}: ${s.label.toLowerCase()} ${gapPts(v)} (n = ${int(r.n)})`;
                return (
                  <g key={s.key} className="hover-mark">
                    <title>{tip}</title>
                    <path d={barPath(bx, y(0) - h, BAR_W, h, true)} className={`bar ${s.className}`} />
                    <rect x={bx - 2} y={M.top} width={BAR_W + 4} height={H - M.top - M.bottom} className="hit" />
                  </g>
                );
              })}

              {/* dashed reference: the wider venue's median spread */}
              {isNum(spread) && (
                <line
                  x1={cx - groupW / 2 - 6}
                  x2={cx + groupW / 2 + 6}
                  y1={y(spread)}
                  y2={y(spread)}
                  className="ref-line"
                >
                  <title>{`${bandLabel(r.band)}: wider median spread ${gapPts(spread)}`}</title>
                </line>
              )}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}
