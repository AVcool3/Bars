/**
 * GradeBadge: the little coloured square with a grade letter (A–D).
 *
 * Data: just a grade letter, or null for sources that are not graded
 * (e.g. options-implied prices, forecasting platforms). Those show a grey
 * "n/a" badge so the column still lines up.
 *
 * Colour comes from CSS (`.grade-A` … `.grade-D` in styles.css). The letter
 * is always visible and the title/aria-label spell it out, so the grade is
 * never communicated by colour alone.
 */
import { GRADE_LABEL, isGrade } from '../lib/grades.js';

/**
 * @param {{ grade: string | null | undefined, size?: 'sm' | 'md' | 'lg' }} props
 */
export default function GradeBadge({ grade, size = 'md' }) {
  if (!isGrade(grade)) {
    return (
      <span className={`grade-badge grade-none size-${size}`} title="Not graded" aria-label="Not graded">
        n/a
      </span>
    );
  }
  const label = `Grade ${GRADE_LABEL[grade]}`;
  return (
    <span className={`grade-badge grade-${grade} size-${size}`} title={label} aria-label={label}>
      {grade}
    </span>
  );
}
