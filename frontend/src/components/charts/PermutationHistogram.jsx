/**
 * PermutationHistogram: is the D-minus-A gap bigger than luck would give?
 *
 * Data: `permutation` from public/data/phase0_results.json:
 *   { observed, p_value, null_hist: { edges: [e0, e1, ...], counts: [c0, ...] } }
 * The grey bars are the D−A gaps we got after randomly shuffling the grade
 * labels 1,000 times (the "null" distribution). The solid vertical line is the
 * real, observed gap. The dashed line is the 95th percentile of the shuffles:
 * H3 passes if the observed line sits to its right.
 *
 * Fixed viewBox, scaled by CSS. Change W/H/M below.
 */
import { isNum, stat } from '../../lib/format.js';
import { linearScale, niceTicks } from './scale.js';

const W = 640;
const H = 260;
// top margin holds two label rows: observed (upper) and the 95th percentile (lower)
const M = { top: 44, right: 20, bottom: 40, left: 48 };

/** 95th percentile of a histogram, by walking the cumulative counts (linear inside a bin). */
export function histPercentile(edges, counts, q = 0.95) {
  const total = counts.reduce((a, b) => a + b, 0);
  if (!total) return null;
  const target = q * total;
  let cum = 0;
  for (let i = 0; i < counts.length; i++) {
    if (cum + counts[i] >= target) {
      const frac = counts[i] ? (target - cum) / counts[i] : 0;
      return edges[i] + frac * (edges[i + 1] - edges[i]);
    }
    cum += counts[i];
  }
  return edges[edges.length - 1];
}

export default function PermutationHistogram({ permutation }) {
  const edges = permutation?.null_hist?.edges ?? [];
  const counts = permutation?.null_hist?.counts ?? [];
  const obs = permutation?.observed;
  if (edges.length < 2 || counts.length !== edges.length - 1) {
    return <p className="muted">No permutation histogram available.</p>;
  }

  // x domain covers the histogram AND the observed value (which is often far right)
  const xmin = Math.min(edges[0], isNum(obs) ? obs : Infinity);
  const xmax = Math.max(edges[edges.length - 1], isNum(obs) ? obs : -Infinity);
  const pad = (xmax - xmin) * 0.04;
  const x = linearScale([xmin - pad, xmax + pad], [M.left, W - M.right]);
  const cmax = Math.max(...counts);
  const y = linearScale([0, cmax * 1.08], [H - M.bottom, M.top]);
  const p95 = histPercentile(edges, counts, 0.95);
  const xTicks = niceTicks(xmin - pad, xmax + pad, 6);
  const yTicks = niceTicks(0, cmax, 4);

  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" role="img" aria-labelledby="perm-title">
        <title id="perm-title">
          {`Permutation test: observed D minus A gap ${stat(obs)} versus ${counts.reduce((a, b) => a + b, 0)} shuffled gaps; p = ${stat(permutation.p_value)}`}
        </title>

        {yTicks.map((t) => (
          <g key={t}>
            <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className="grid" />
            <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tick">
              {t}
            </text>
          </g>
        ))}
        {xTicks.map((t) => (
          <text key={t} x={x(t)} y={H - M.bottom + 16} textAnchor="middle" className="tick">
            {stat(t, 2)}
          </text>
        ))}
        <text x={(M.left + W - M.right) / 2} y={H - 4} textAnchor="middle" className="axis-title">
          D − A gap in mean excess Brier
        </text>
        <text transform={`translate(12 ${(M.top + H - M.bottom) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">
          Shuffles
        </text>

        {/* histogram bars, with a 2 px gap between neighbours */}
        {counts.map((c, i) => {
          const x0 = x(edges[i]) + 1;
          const w = Math.max(x(edges[i + 1]) - x(edges[i]) - 2, 1);
          return (
            <g key={i} className="hover-mark">
              <title>{`Gap ${stat(edges[i])} to ${stat(edges[i + 1])}: ${c} shuffles`}</title>
              <rect x={x0} y={y(c)} width={w} height={Math.max(H - M.bottom - y(c), 0)} rx="2" className="bar series-null" />
            </g>
          );
        })}

        {/* 95th percentile of the shuffles: the H3 threshold */}
        {isNum(p95) && (
          <g>
            <line x1={x(p95)} x2={x(p95)} y1={M.top - 14} y2={H - M.bottom} className="ref-line" />
            <text x={x(p95) - 4} y={M.top - 6} textAnchor="end" className="ref-label">
              95% of shuffles below {stat(p95)}
            </text>
          </g>
        )}

        {/* observed gap */}
        {isNum(obs) && (
          <g>
            <line x1={x(obs)} x2={x(obs)} y1={M.top - 34} y2={H - M.bottom} className="observed-line" />
            {/* label sits right of the line, or left of it when the line is near the right edge */}
            <text
              x={x(obs) > W - 160 ? x(obs) - 4 : x(obs) + 4}
              y={M.top - 26}
              textAnchor={x(obs) > W - 160 ? 'end' : 'start'}
              className="observed-label"
            >
              observed {stat(obs)}
            </text>
          </g>
        )}
      </svg>
      <figcaption className="muted small">
        Observed gap {stat(obs)}; p = {stat(permutation.p_value)} (share of shuffles at least as large).
      </figcaption>
    </figure>
  );
}
