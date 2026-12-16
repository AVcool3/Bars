/**
 * Everything about the A–D letter in one place: the order, the human labels
 * and the CSS variable that holds each letter's colour.
 *
 * What the letter means now: a LIQUIDITY TIER. It describes how much trading
 * stood behind a price over the past 7 days (volume, trade count, staleness,
 * spreads, price impact). Three pre-registered tests found it does NOT predict
 * which prices end up wrong, so nothing in the UI should present it as a
 * trust, quality or accuracy score. Keep these labels descriptive.
 *
 * (The code still calls it "grade" because that is the API field name.)
 *
 * The actual colours live in src/styles.css (search for "--grade-A") so light
 * and dark mode can each have their own values. To recolour the tiers,
 * change those CSS variables; nothing here needs to change.
 *
 * Tiers are never shown by colour alone: the letter is always printed too.
 */

export const GRADES = ['A', 'B', 'C', 'D'];

/** UI name for the letter. Change it here to rename it everywhere. */
export const TIER_NAME = 'Liquidity tier';

/** Shown instead of a letter when the API sends grade: null. */
export const NO_TIER_TEXT = 'not enough trading data';

/** Descriptive (not evaluative) one-liners for each tier. */
export const GRADE_LABEL = {
  A: 'A: deep, active trading',
  B: 'B: moderate trading',
  C: 'C: thin or patchy trading',
  D: 'D: very thin trading; small orders can move the price',
};

/** True for the four valid letters. */
export function isGrade(g) {
  return GRADES.includes(g);
}

/** CSS colour for a tier's marks (dots, bars). Unknown/null tier -> neutral ink. */
export function gradeColor(g) {
  return isGrade(g) ? `var(--grade-${g})` : 'var(--ink-unrated)';
}
