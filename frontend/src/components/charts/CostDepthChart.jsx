/**
 * CostDepthChart: how much did it cost an attacker to move the price,
 * versus how deep the market was, and did the grade notice?
 *
 * Data: `attacks` from public/data/attacks.json:
 *   [{ attack, depth_usd, budget_usd, price_move, cost_usd,
 *      grade_before, grade_after, detected }, ...]
 *
 * x = market depth in dollars (log scale).
 * y = cost per percentage point of price move = cost_usd / (price_move * 100)
 *     (log scale). Points high and to the right = expensive to manipulate.
 * Marker: filled circle = the grade caught it (dropped / flagged);
 *         hollow X = the grade missed it. Shape AND colour both encode this,
 *         so the chart still works in greyscale or for colour-blind readers.
 *
 * FREE attacks (cost_usd = 0): a log axis cannot show $0, and these are the
 * most important rows (e.g. "wash_wide" costs nothing because the simulator
 * charges no trading fees). So they get their own lane BELOW the log plot,
 * labelled "$0", separated by a dashed line, and drawn as a DIAMOND (filled
 * green = caught, hollow red = missed), with a legend entry
 * "Costs $0 in the simulation". They are drawn whatever their price move.
 *
 * Rows that cost money but did not move the price (price_move <= 0) have no
 * meaningful cost per point; they are not plotted and are counted in a note
 * under the chart instead, so nothing disappears silently.
 *
 * Fixed viewBox, scaled by CSS. Change W/H/M/FREE_LANE below; colours are
 * --status-good / --status-critical in styles.css.
 */
import { dollars, isNum } from '../../lib/format.js';
import { Legend } from './ExcessBrierChart.jsx';
import { logScale, logTicks } from './scale.js';

const W = 640;
const H = 350;
const M = { top: 16, right: 20, bottom: 44, left: 64 };
const FREE_LANE = 46; // px height of the "$0" lane at the bottom of the plot (diamonds + label)
const DODGE_PX = 8; // sideways spread for marks that share a depth

/** Dollars an attacker paid per 1 percentage point of price move. Null if not computable. */
export function costPerPoint(a) {
  if (!isNum(a.cost_usd) || !isNum(a.price_move) || a.price_move <= 0) return null;
  return a.cost_usd / (Math.abs(a.price_move) * 100);
}

/** True for an attack that cost the attacker nothing (exactly $0). */
export function isFree(a) {
  return isNum(a?.cost_usd) && a.cost_usd === 0;
}

/** "+16 pts" / "−0.5 pts" for tooltips (price_move is a probability). */
function moveText(m) {
  if (!isNum(m)) return '? pts';
  const v = m * 100;
  return `${v > 0 ? '+' : ''}${(Math.abs(v) < 1 ? v.toFixed(1) : Math.round(v).toString()).replace('-', '−')} pts`;
}

export default function CostDepthChart({ attacks }) {
  const all = (attacks ?? []).filter((a) => a && isNum(a.depth_usd) && a.depth_usd > 0);
  // Split into the three groups described in the header comment.
  const free = all.filter(isFree).map((a) => ({ ...a, lane: 'free' }));
  const paid = all
    .filter((a) => !isFree(a))
    .map((a) => ({ ...a, cpp: costPerPoint(a), lane: 'log' }))
    .filter((a) => isNum(a.cpp) && a.cpp > 0);
  const unplotted = (attacks ?? []).length - free.length - paid.length;
  const pts = [...paid, ...free];
  if (pts.length === 0) return <p className="muted">No attacks to plot.</p>;

  // x domain: every plotted depth, padded by a factor of 2 each side (log space).
  const xs = pts.map((p) => p.depth_usd);
  const xd = [Math.min(...xs) / 2, Math.max(...xs) * 2];
  const x = logScale(xd, [M.left, W - M.right]);

  // y: the log area sits above the free lane. With no paid rows, pick a
  // harmless default domain so the (empty) log area still has gridlines.
  const logBottom = H - M.bottom - FREE_LANE;
  const ys = paid.map((p) => p.cpp);
  const yd = ys.length ? [Math.min(...ys) / 2, Math.max(...ys) * 2] : [1, 1000];
  const y = logScale(yd, [logBottom, M.top]);
  // Inside the $0 lane: diamonds in the upper part, the lane's label under them.
  const freeY = logBottom + 17; // centre line of the diamonds
  const freeLabelY = logBottom + FREE_LANE - 4; // baseline of the lane label

  // Simulations use a few fixed depths, so many marks share an x value and
  // would sit on top of each other. Spread them sideways a few pixels
  // ("dodge"), separately in each lane. The tooltip still shows the exact depth.
  const count = {};
  pts.forEach((p) => {
    const k = `${p.lane}|${p.depth_usd}`;
    count[k] = (count[k] ?? 0) + 1;
  });
  const seen = {};
  pts.forEach((p) => {
    const k = `${p.lane}|${p.depth_usd}`;
    const i = (seen[k] = (seen[k] ?? -1) + 1);
    p.dx = (i - (count[k] - 1) / 2) * DODGE_PX;
  });

  const caught = pts.filter((p) => p.detected).length;
  const legend = [
    { label: 'Grade caught it', className: 'status-good' },
    { label: 'Grade missed it', className: 'status-critical swatch-x' },
  ];
  if (free.length) legend.push({ label: 'Costs $0 in the simulation', className: 'swatch-diamond' });

  return (
    <figure className="chart">
      <Legend items={legend} />
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" role="img" aria-labelledby="cd-title">
        <title id="cd-title">
          {`Cost to move the price versus market depth for ${pts.length} simulated attacks` +
            (free.length ? ` (${free.length} cost $0 and are shown in the bottom lane)` : '') +
            `; ${caught} caught by the grade, ${pts.length - caught} missed`}
        </title>

        {logTicks(...xd).map((t) => (
          <g key={`x${t}`}>
            <line x1={x(t)} x2={x(t)} y1={M.top} y2={H - M.bottom} className="grid" />
            <text x={x(t)} y={H - M.bottom + 16} textAnchor="middle" className="tick">
              {dollars(t)}
            </text>
          </g>
        ))}
        {ys.length > 0 &&
          logTicks(...yd).map((t) => (
            <g key={`y${t}`}>
              <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className="grid" />
              <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tick">
                {dollars(t)}
              </text>
            </g>
          ))}

        {/* the $0 lane: dashed "axis break" line, a "$0" tick and a lane label */}
        {free.length > 0 && (
          <g data-testid="free-lane">
            <line x1={M.left} x2={W - M.right} y1={logBottom + 2} y2={logBottom + 2} className="ref-line" />
            <text x={M.left - 8} y={freeY} dy="0.32em" textAnchor="end" className="tick tick-strong">
              $0
            </text>
            <text x={W - M.right - 4} y={freeLabelY} textAnchor="end" className="ref-label">
              free: costs $0 in the simulation (no fees)
            </text>
          </g>
        )}

        <text x={(M.left + W - M.right) / 2} y={H - 6} textAnchor="middle" className="axis-title">
          Market depth (log scale)
        </text>
        <text transform={`translate(14 ${(M.top + logBottom) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">
          Cost per 1-point move (log)
        </text>

        {pts.map((p, i) => {
          const cx = x(p.depth_usd) + p.dx;
          const cy = p.lane === 'free' ? freeY : y(p.cpp);
          const cost = p.lane === 'free' ? 'cost $0 (free)' : `spent ${dollars(p.cost_usd)} (${dollars(p.cpp)} per point)`;
          const tip =
            `${p.attack}: depth ${dollars(p.depth_usd)}, ${cost}, price moved ${moveText(p.price_move)}; ` +
            `grade ${p.grade_before ?? '?'} → ${p.grade_after ?? '?'}, ${p.detected ? 'caught' : 'missed'}`;
          return (
            <g key={i} className="hover-mark" data-testid="attack-point" data-free={p.lane === 'free' ? 'true' : undefined}>
              <title>{tip}</title>
              {p.lane === 'free' ? (
                // diamond = free; filled green if caught, hollow red if missed
                <polygon
                  points={`${cx},${cy - 7} ${cx + 7},${cy} ${cx},${cy + 7} ${cx - 7},${cy}`}
                  className={p.detected ? 'mark-good dot-ring' : 'mark-critical'}
                />
              ) : p.detected ? (
                <circle cx={cx} cy={cy} r="6" className="mark-good dot-ring" />
              ) : (
                <path
                  d={`M${cx - 5},${cy - 5} L${cx + 5},${cy + 5} M${cx - 5},${cy + 5} L${cx + 5},${cy - 5}`}
                  className="mark-critical"
                />
              )}
              <circle cx={cx} cy={cy} r="12" className="hit" />
            </g>
          );
        })}
      </svg>
      {unplotted > 0 && (
        <figcaption className="muted small">
          {unplotted} attack{unplotted === 1 ? '' : 's'} cost money but did not move the price toward the target, so
          {unplotted === 1 ? ' it has' : ' they have'} no cost per point and {unplotted === 1 ? 'is' : 'are'} only in the table.
        </figcaption>
      )}
    </figure>
  );
}
