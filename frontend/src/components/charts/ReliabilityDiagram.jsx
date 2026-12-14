/**
 * ReliabilityDiagram: "when the price said X%, how often did it happen?"
 * One small square panel per grade (small multiples), side by side.
 *
 * Data: `reliability` from public/data/phase0_results.json:
 *   [{ grade: "A", bins: [{ p_mean, y_mean, n, ci: [lo, hi] }, ...] }, ...]
 *   p_mean = average price in the bin (x), y_mean = share that resolved YES (y),
 *   ci = 95% interval for y_mean, n = markets in the bin.
 *
 * How to read it: points on the dashed diagonal = perfectly calibrated.
 * Points flatter than the diagonal (pulled toward 50%) = prices were
 * over-confident, which is what we expect for thin (grade D) markets.
 *
 * Each panel is its own SVG with a fixed viewBox (S x S); CSS lays the
 * panels out in a responsive grid. Point colour = the grade colour.
 */
import { gradeColor, GRADES } from '../../lib/grades.js';
import { isNum, pct } from '../../lib/format.js';
import { linearScale } from './scale.js';

const S = 240; // panel size in viewBox units
// left margin leaves room for the y tick labels AND the rotated axis title
const M = { top: 12, right: 12, bottom: 34, left: 54 };
const TICKS = [0, 0.5, 1];

export default function ReliabilityDiagram({ reliability }) {
  const byGrade = Object.fromEntries((reliability ?? []).map((r) => [r.grade, r]));
  // keep A–D order even if the file lists them differently; skip absent grades
  const panels = GRADES.filter((g) => byGrade[g]).map((g) => byGrade[g]);
  if (panels.length === 0) return <p className="muted">No reliability data.</p>;

  return (
    <div className="small-multiples">
      {panels.map((p) => (
        <Panel key={p.grade} grade={p.grade} bins={p.bins ?? []} />
      ))}
    </div>
  );
}

function Panel({ grade, bins }) {
  const x = linearScale([0, 1], [M.left, S - M.right]);
  const y = linearScale([0, 1], [S - M.bottom, M.top]);
  const color = gradeColor(grade);
  const pts = bins.filter((b) => isNum(b.p_mean) && isNum(b.y_mean)).sort((a, b) => a.p_mean - b.p_mean);
  const titleId = `rel-${grade}`;

  return (
    <figure className="panel">
      <figcaption className="panel-title">
        <span className={`grade-badge grade-${grade} size-sm`} aria-hidden="true">
          {grade}
        </span>{' '}
        Grade {grade}
      </figcaption>
      <svg viewBox={`0 0 ${S} ${S}`} className="chart-svg" role="img" aria-labelledby={titleId}>
        <title id={titleId}>
          {`Reliability for grade ${grade}: ` +
            pts.map((b) => `priced ${pct(b.p_mean)}, happened ${pct(b.y_mean)} (n ${b.n})`).join('; ')}
        </title>

        {/* gridlines + tick labels on both axes */}
        {TICKS.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={M.top} y2={S - M.bottom} className="grid" />
            <line x1={M.left} x2={S - M.right} y1={y(t)} y2={y(t)} className="grid" />
            <text x={x(t)} y={S - M.bottom + 14} textAnchor={t === 0 ? 'start' : t === 1 ? 'end' : 'middle'} className="tick">
              {pct(t)}
            </text>
            <text x={M.left - 6} y={y(t)} dy="0.32em" textAnchor="end" className="tick">
              {pct(t)}
            </text>
          </g>
        ))}
        <text x={(M.left + S - M.right) / 2} y={S - 4} textAnchor="middle" className="axis-title">
          Price
        </text>
        <text transform={`translate(10 ${(M.top + S - M.bottom) / 2}) rotate(-90)`} textAnchor="middle" className="axis-title">
          Happened
        </text>

        {/* perfect-calibration reference diagonal (dashed, secondary ink) */}
        <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} className="ref-line" />

        {/* thin connecting line through the bins */}
        <polyline
          points={pts.map((b) => `${x(b.p_mean)},${y(b.y_mean)}`).join(' ')}
          fill="none"
          stroke={color}
          strokeWidth="2"
          strokeLinejoin="round"
          strokeLinecap="round"
          opacity="0.6"
        />

        {pts.map((b, i) => (
          <g key={i} className="hover-mark">
            <title>{`Priced ~${pct(b.p_mean)} → happened ${pct(b.y_mean)} (95% CI ${pct(b.ci?.[0])}–${pct(b.ci?.[1])}), n = ${b.n}`}</title>
            {isNum(b.ci?.[0]) && isNum(b.ci?.[1]) && (
              <line x1={x(b.p_mean)} x2={x(b.p_mean)} y1={y(b.ci[0])} y2={y(b.ci[1])} stroke={color} strokeWidth="2" strokeLinecap="round" />
            )}
            {/* dot with a 2 px surface-coloured ring so it stays readable over the whisker */}
            <circle cx={x(b.p_mean)} cy={y(b.y_mean)} r="5" fill={color} className="dot-ring" />
            <circle cx={x(b.p_mean)} cy={y(b.y_mean)} r="12" className="hit" />
          </g>
        ))}
      </svg>
    </figure>
  );
}
