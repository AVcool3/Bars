/**
 * GradeBadge: the little coloured square with a liquidity-tier letter (A–D).
 *
 * The letter is a LIQUIDITY TIER: it describes how actively the market
 * traded over the past 7 days. It is not a trust or accuracy score (see
 * src/lib/grades.js for why), so the tooltip only describes trading.
 *
 * Data: just a letter, or null. Null shows a grey "n/a" badge so the column
 * still lines up; its tooltip says why (not enough trading data, or a source
 * such as options or forecasters that has no tier at all).
 *
 * Props:
 *   grade      'A' | 'B' | 'C' | 'D' | null
 *   size       'sm' | 'md' | 'lg'
 *   meaning    optional longer explanation (the API's `grade_meaning`),
 *              appended to the tooltip
 *   nullTitle  tooltip / label used when grade is null
 *
 * Colour comes from CSS (`.grade-A` … `.grade-D` in styles.css). The letter
 * is always visible and the title/aria-label spell it out, so the tier is
 * never communicated by colour alone.
 */
import { GRADE_LABEL, NO_TIER_TEXT, TIER_NAME, isGrade } from '../lib/grades.js';

/**
 * @param {{ grade: string | null | undefined, size?: 'sm' | 'md' | 'lg',
 *           meaning?: string | null, nullTitle?: string }} props
 */
export default function GradeBadge({ grade, size = 'md', meaning = null, nullTitle }) {
  if (!isGrade(grade)) {
    const label = nullTitle ?? `${TIER_NAME}: ${NO_TIER_TEXT}`;
    return (
      <span className={`grade-badge grade-none size-${size}`} title={label} aria-label={label}>
        n/a
      </span>
    );
  }
  const label = `${TIER_NAME} ${GRADE_LABEL[grade]}`;
  // tooltip may carry the longer API explanation; the aria-label stays short
  const title = typeof meaning === 'string' && meaning ? `${label}. ${meaning}` : label;
  return (
    <span className={`grade-badge grade-${grade} size-${size}`} title={title} aria-label={label}>
      {grade}
    </span>
  );
}
