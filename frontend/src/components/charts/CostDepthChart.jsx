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
 * Fixed viewBox, scaled by CSS. Change W/H/M below; colours are
 * --status-good / --status-critical in styles.css.
 */
import { dollars, isNum } from '../../lib/format.js';
import { Legend } from './ExcessBrierChart.jsx';
import { logScale, logTicks } from './scale.js';

const W = 640;
const H = 320;
const M = { top: 16, right: 20, bottom: 44, left: 64 };

/** Dollars an attacker paid per 1 percentage point of price move. Null if not computable. */
export function costPerPoint(a) {
  if (!isNum(a.cost_usd) || !isNum(a.price_move) || a.price_move <= 0) return null;
  return a.cost_usd / (Math.abs(a.price_move) * 100);
}

export default function CostDepthChart({ attacks }) {
  // only points we can place on a log-log chart (positive x and y)
  const pts = (attacks ?? [])
    .map((a) => ({ ...a, cpp: costPerPoint(a) }))
    .filter((a) => isNum(a.depth_usd) && a.depth_usd > 0 && isNum(a.cpp) && a.cpp > 0);
  if (pts.length === 0) return <p className="muted">No attacks to plot.</p>;

  // domains: the data range padded by a factor of 2 on each side (log space).
  // Gridlines/ticks are drawn only at the powers of ten inside that range.
  const xs = pts.map((p) => p.depth_usd);
  const ys = pts.map((p) => p.cpp);
  const xd = [Math.min(...xs) / 2, Math.max(...xs) * 2];
  const yd = [Math.min(...ys) / 2, Math.max(...ys) * 2];
  const x = logScale(xd, [M.left, W - M.right]);
  const y = logScale(yd, [H - M.bottom, M.top]);

  // Simulations use a few fixed depths, so many marks share an x value and
  // would sit on top of each other. Spread them sideways a few pixels
  // ("dodge"), in data order. The tooltip still shows the exact depth.
  const DODGE_PX = 8;
  const byDepth = {};
  pts.forEach((p) => (byDepth[p.depth_usd] = (byDepth[p.depth_usd] ?? 0) + 1));
  const seen = {};
  pts.forEach((p) => {
    const k = (seen[p.depth_usd] = (seen[p.depth_usd] ?? -1) + 1);
    p.dx = (k - (byDepth[p.depth_usd] - 1) / 2) * DODGE_PX;
  });

  return (
    <figure className="chart">
      <Legend
        items={[
          { label: 'Grade caught it', className: 'status-good' },
          { label: 'Grade missed it', className: 'status-critical swatch-x' },
        ]}
      />
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" role="img" aria-labelledby="cd-title">
        <title id="cd-title">
          {`Cost to move the price versus market depth for ${pts.length} simulated attacks; ` +
            `${pts.filter((p) => p.detected).length} caught by the grade, ${pts.filter((p) => !p.detected).length} missed`}
        </title>

        {logTicks(...xd).map((t) => (
          <g key={`x${t}`}>
            <line x1={x(t)} x2={x(t)} y1={M.top} y2={H - M.bottom} className="grid" />
            <text x={x(t)} y={H - M.bottom + 16} textAnchor="middle" className="tick">
              {dollars(t)}
            </text>
          </g>
        ))}
        {logTicks(...yd).map((t) => (
          <g key={`y${t}`}>
            <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className="grid" />
            <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tick">
              {dollars(t)}
            </text>
          </g>
        ))}
        <text x={(M.left + W - M.right) / 2} y={H - 6} textAnchor="middle" className="axis-title">
          Market depth (log scale)
        </text>
        <text transform={`translate(14 ${(M.top + H - M.bottom) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">
          Cost per 1-point move (log)
        </text>

        {pts.map((p, i) => {
          const cx = x(p.depth_usd) + p.dx;
          const cy = y(p.cpp);
          const tip =
            `${p.attack}: depth ${dollars(p.depth_usd)}, spent ${dollars(p.cost_usd)} to move the price ` +
            `${Math.round(p.price_move * 100)} pts (${dollars(p.cpp)} per point); grade ${p.grade_before ?? '?'} → ` +
            `${p.grade_after ?? '?'}, ${p.detected ? 'caught' : 'missed'}`;
          return (
            <g key={i} className="hover-mark" data-testid="attack-point">
              <title>{tip}</title>
              {p.detected ? (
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
    </figure>
  );
}
