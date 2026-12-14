/**
 * CiStrip: a tiny inline chart for a table cell: a dot for an estimate and a
 * line for its 95% CI, on a shared scale with a vertical line at zero.
 *
 * Used in the by-category table on the Evidence page so you can see at a
 * glance whether each interval crosses zero. Pass the same `domain` to every
 * row so they are comparable. Exact numbers sit in the neighbouring cells.
 */
import { isNum } from '../../lib/format.js';
import { linearScale } from './scale.js';

const W = 160;
const H = 18;

export default function CiStrip({ estimate, ci, domain, label }) {
  const x = linearScale(domain, [6, W - 6]);
  const ok = isNum(ci?.[0]) && isNum(ci?.[1]);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="ci-strip" role="img" aria-label={label}>
      <line x1={x(0)} x2={x(0)} y1="1" y2={H - 1} className="axis-zero" />
      {ok && <line x1={x(ci[0])} x2={x(ci[1])} y1={H / 2} y2={H / 2} className="ci-strip-line" />}
      {isNum(estimate) && <circle cx={x(estimate)} cy={H / 2} r="4" className="ci-strip-dot dot-ring" />}
    </svg>
  );
}
