/**
 * DisagreementBadge: how much the independent sources disagree.
 *
 * Data: `disagreement` from a reliability object:
 *   { value: 0.07, level: "low" | "medium" | "high" }
 * `value` is the spread between sources as a probability (0.07 = 7 points).
 * If disagreement is missing (e.g. only one source), the badge says so
 * instead of inventing a level.
 *
 * Colours: low = neutral, medium = amber, high = red (see `.disagree-*` in
 * styles.css). The level word is always printed, so colour is a bonus.
 */
import { isNum } from '../lib/format.js';

const LEVEL_TEXT = { low: 'Low', medium: 'Medium', high: 'High' };

export default function DisagreementBadge({ disagreement, sourceCount }) {
  const level = disagreement?.level;
  if (!LEVEL_TEXT[level]) {
    const why = sourceCount <= 1 ? 'single source' : 'not available';
    return (
      <span className="disagree disagree-none" title="Disagreement needs at least two sources">
        Disagreement: {why}
      </span>
    );
  }
  const pts = isNum(disagreement.value) ? Math.round(disagreement.value * 100) : null;
  return (
    <span
      className={`disagree disagree-${level}`}
      title="Spread between the independent sources, in percentage points"
    >
      <span className="disagree-dot" aria-hidden="true" />
      {LEVEL_TEXT[level]} disagreement
      {pts !== null && <span className="disagree-value"> ({pts} pt spread)</span>}
    </span>
  );
}
