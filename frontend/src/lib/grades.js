/**
 * Everything about grades in one place: the order, the human labels and the
 * CSS variable that holds each grade's colour.
 *
 * The actual colours live in src/styles.css (search for "--grade-A") so light
 * and dark mode can each have their own values. To recolour the grades,
 * change those CSS variables; nothing here needs to change.
 *
 * Grades are never shown by colour alone: the letter is always printed too.
 */

export const GRADES = ['A', 'B', 'C', 'D'];

export const GRADE_LABEL = {
  A: 'A: deep, active market',
  B: 'B: reasonably liquid',
  C: 'C: thin or patchy trading',
  D: 'D: very thin, easy to push around',
};

/** Short words used in tooltips/aria-labels. */
export const GRADE_WORD = { A: 'best', B: 'good', C: 'weak', D: 'worst' };

/** True for the four valid grade letters. */
export function isGrade(g) {
  return GRADES.includes(g);
}

/** CSS colour for a grade's marks (dots, bars). Unknown/null grade -> neutral ink. */
export function gradeColor(g) {
  return isGrade(g) ? `var(--grade-${g})` : 'var(--ink-unrated)';
}
