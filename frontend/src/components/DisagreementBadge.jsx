/**
 * DisagreementBadge: how far apart the independent sources' prices are.
 *
 * Data: `disagreement` from a reliability object:
 *   { value: 0.07, level: "low" | "medium" | "high" | null, measure: "range" }
 * `value` is the RANGE of the source prices (highest minus lowest) as a
 * probability, so 0.07 means the sources are 7 percentage points apart.
 * Levels (set by the API):
 *   low    ≤ 2 points  (within typical trading fees, so not meaningful)
 *   medium ≤ 5 points
 *   high   > 5 points
 * If disagreement is missing (e.g. only one source) the badge says so instead
 * of inventing a level.
 *
 * Colours: low = neutral, medium = amber, high = red (see `.disagree-*` in
 * styles.css). The level word is always printed, so colour is a bonus.
 */
import { isNum, pointsText } from '../lib/format.js';

const LEVEL_TEXT = { low: 'Low', medium: 'Medium', high: 'High' };

/** Tooltip per level, so readers know where the cut-offs are. */
const LEVEL_HINT = {
  low: 'Sources are within 2 points of each other: about the size of trading fees.',
  medium: 'Sources are 2 to 5 points apart.',
  high: 'Sources are more than 5 points apart. Check that they describe the same contract.',
};

export default function DisagreementBadge({ disagreement, sourceCount }) {
  const level = disagreement?.level;
  const gap = isNum(disagreement?.value) ? pointsText(disagreement.value) : null;

  if (!LEVEL_TEXT[level]) {
    // No level: either a single source, or the API could not compute one.
    // If a gap number still arrived, show it without a level word.
    const why = sourceCount <= 1 ? 'single source' : gap ? `${gap} apart` : 'not available';
    return (
      <span className="disagree disagree-none" title="Disagreement needs at least two sources" data-testid="disagreement">
        Disagreement: {why}
      </span>
    );
  }
  return (
    <span className={`disagree disagree-${level}`} title={LEVEL_HINT[level]} data-testid="disagreement">
      <span className="disagree-dot" aria-hidden="true" />
      {LEVEL_TEXT[level]} disagreement
      {gap && <span className="disagree-value"> (sources {gap} apart, highest minus lowest)</span>}
    </span>
  );
}
