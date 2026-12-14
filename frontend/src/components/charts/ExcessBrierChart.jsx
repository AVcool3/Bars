/**
 * ExcessBrierChart: mean excess Brier score by grade (A–D), with 95% CI
 * whiskers, comparing grade v0 (blue) with the volume-only baseline (grey).
 *
 * Data: `by_grade.grade_v0` and `by_grade.volume_only` from
 * public/data/phase0_results.json, each a list of
 *   { grade, n, mean_excess_brier, ci: [lo, hi], brier, calibration_slope }
 *
 * How to read it: 0 = the price was as accurate as a perfectly calibrated
 * price would be. Higher = the price was further from what happened. If the
 * grade works, bars should rise from A to D, and the blue (grade) bars should
 * rise more steeply than the grey (volume-only) ones.
 *
 * Layout: fixed viewBox (W x H) scaled to the container width by CSS.
 * Change W/H/margins below; colours are CSS variables (--series-grade,
 * --series-baseline) in styles.css. Exact numbers are in the table under
 * the chart on the Evidence page, so values are not printed on every bar.
 */
import { GRADES } from '../../lib/grades.js';
import { isNum, stat } from '../../lib/format.js';
import { linearScale, niceDomain, niceTicks } from './scale.js';

const W = 640;
const H = 300;
const M = { top: 16, right: 16, bottom: 40, left: 56 }; // margins for axis labels
const BAR_W = 24; // mark spec: bars at most 24 px thick
const GAP = 2; // 2 px surface gap between the two bars of a group

/** The two series drawn, in order. Add grade_v1 here to show it too. */
const SERIES = [
  { key: 'grade_v0', label: 'Grade v0 (pre-registered)', className: 'series-grade' },
  { key: 'volume_only', label: 'Volume-only baseline', className: 'series-baseline' },
];

export default function ExcessBrierChart({ byGrade }) {
  // Look up rows by grade so a missing grade simply leaves a gap.
  const rows = SERIES.map((s) => {
    const map = Object.fromEntries((byGrade?.[s.key] ?? []).map((r) => [r.grade, r]));
    return { ...s, map };
  });

  // y domain: include 0 and every CI end, then round outwards.
  const values = [0];
  rows.forEach((s) =>
    Object.values(s.map).forEach((r) => {
      [r.mean_excess_brier, r.ci?.[0], r.ci?.[1]].forEach((v) => isNum(v) && values.push(v));
    }),
  );
  const [y0, y1] = niceDomain(Math.min(...values), Math.max(...values), 5);
  const y = linearScale([y0, y1], [H - M.bottom, M.top]);
  const ticks = niceTicks(y0, y1, 5);

  // one band per grade along x
  const plotW = W - M.left - M.right;
  const band = plotW / GRADES.length;
  const groupW = SERIES.length * BAR_W + (SERIES.length - 1) * GAP;

  return (
    <figure className="chart">
      <Legend items={SERIES} />
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="chart-svg"
        role="img"
        aria-labelledby="eb-title eb-desc"
      >
        <title id="eb-title">Mean excess Brier score by grade</title>
        <desc id="eb-desc">
          Grouped bars for grades A to D comparing grade v0 with the volume-only baseline, each with a 95%
          confidence interval. Higher means less accurate prices.
        </desc>

        {/* horizontal gridlines + y tick labels */}
        {ticks.map((t) => (
          <g key={t}>
            <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} className={t === 0 ? 'axis-zero' : 'grid'} />
            <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tick">
              {stat(t, 2)}
            </text>
          </g>
        ))}
        {/* y axis title, rotated */}
        <text
          className="axis-title"
          transform={`translate(14 ${(M.top + H - M.bottom) / 2}) rotate(-90)`}
          textAnchor="middle"
        >
          Mean excess Brier
        </text>

        {GRADES.map((g, gi) => {
          const cx = M.left + band * gi + band / 2;
          return (
            <g key={g}>
              <text x={cx} y={H - M.bottom + 22} textAnchor="middle" className="tick tick-strong">
                Grade {g}
              </text>
              {rows.map((s, si) => {
                const r = s.map[g];
                if (!r || !isNum(r.mean_excess_brier)) return null;
                const bx = cx - groupW / 2 + si * (BAR_W + GAP);
                const v = r.mean_excess_brier;
                const top = Math.min(y(v), y(0));
                const h = Math.max(Math.abs(y(v) - y(0)), 1);
                const tip = `${s.label}, grade ${g}: ${stat(v)} (95% CI ${stat(r.ci?.[0])} to ${stat(r.ci?.[1])}), n = ${r.n}`;
                return (
                  <g key={s.key} className="hover-mark">
                    <title>{tip}</title>
                    {/* bar: rounded at the data end, square at the zero baseline */}
                    <path d={barPath(bx, top, BAR_W, h, v >= 0)} className={`bar ${s.className}`} />
                    {/* CI whisker with small caps */}
                    {isNum(r.ci?.[0]) && isNum(r.ci?.[1]) && (
                      <g className="whisker">
                        <line x1={bx + BAR_W / 2} x2={bx + BAR_W / 2} y1={y(r.ci[0])} y2={y(r.ci[1])} />
                        <line x1={bx + BAR_W / 2 - 5} x2={bx + BAR_W / 2 + 5} y1={y(r.ci[0])} y2={y(r.ci[0])} />
                        <line x1={bx + BAR_W / 2 - 5} x2={bx + BAR_W / 2 + 5} y1={y(r.ci[1])} y2={y(r.ci[1])} />
                      </g>
                    )}
                    {/* invisible wider hit area so the tooltip is easy to trigger */}
                    <rect x={bx - 2} y={M.top} width={BAR_W + 4} height={H - M.top - M.bottom} className="hit" />
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

/**
 * SVG path for a bar with a 4 px rounded end on the data side and a square
 * end on the baseline side. `up` = bar grows upward (positive value).
 */
export function barPath(x, y, w, h, up) {
  const r = Math.min(4, h / 2, w / 2);
  if (up) {
    return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
  }
  return `M${x},${y} V${y + h - r} Q${x},${y + h} ${x + r},${y + h} H${x + w - r} Q${x + w},${y + h} ${x + w},${y + h - r} V${y} Z`;
}

/** Simple HTML legend: a colour swatch + text for each series. */
export function Legend({ items }) {
  return (
    <ul className="legend" aria-label="Legend">
      {items.map((it) => (
        <li key={it.label}>
          <span className={`swatch ${it.className}`} aria-hidden="true" />
          {it.label}
        </li>
      ))}
    </ul>
  );
}
