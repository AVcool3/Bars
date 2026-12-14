/**
 * Small formatting + math helpers shared by every component.
 *
 * Everything in the data files is a probability in [0, 1]. The UI shows
 * percentages ("62%") and interval half-widths in percentage points ("± 9").
 * Keep all rounding rules here so they stay consistent across the site.
 */

/** Clamp a number into [lo, hi]. Non-numbers pass through as null. */
export function clamp(x, lo = 0, hi = 1) {
  if (typeof x !== 'number' || Number.isNaN(x)) return null;
  return Math.min(hi, Math.max(lo, x));
}

/** True when `v` is a finite number (not null / undefined / NaN). */
export function isNum(v) {
  return typeof v === 'number' && Number.isFinite(v);
}

/**
 * Turn an interval coming from the data into something safe to draw:
 *  - returns null if it is missing or malformed (callers then draw no bar),
 *  - swaps the ends if they arrive reversed,
 *  - clamps both ends into [0, 1] (a calibration band can never leave 0–100%).
 * @param {[number, number] | null | undefined} iv
 * @returns {[number, number] | null}
 */
export function safeInterval(iv) {
  if (!Array.isArray(iv) || iv.length !== 2 || !isNum(iv[0]) || !isNum(iv[1])) return null;
  const lo = clamp(Math.min(iv[0], iv[1]));
  const hi = clamp(Math.max(iv[0], iv[1]));
  return [lo, hi];
}

/**
 * Probability -> "62%". Values that would round to 0% or 100% but are not
 * exactly 0 or 1 are shown as "<1%" / ">99%" so we never claim certainty
 * the market does not have.
 */
export function pct(p) {
  if (!isNum(p)) return '–';
  const c = clamp(p);
  if (c === 0) return '0%';
  if (c === 1) return '100%';
  const r = Math.round(c * 100);
  if (r === 0) return '<1%';
  if (r === 100) return '>99%';
  return `${r}%`;
}

/** Probability -> whole percentage points as a number (0.62 -> 62). */
export function points(p) {
  return Math.round(clamp(p) * 100);
}

/**
 * Half-width of an interval in percentage points, for the "62% ± 9" headline.
 * Intervals are often asymmetric (e.g. 53–70 around 62); the headline uses the
 * average half-width and the exact range is shown next to it.
 * Returns null when there is no interval.
 */
export function plusMinus(iv) {
  const s = safeInterval(iv);
  if (!s) return null;
  const hw = ((s[1] - s[0]) / 2) * 100;
  // toFixed first: (0.70 - 0.53) / 2 * 100 is 8.4999999 in floating point,
  // but we want the intended 8.5 to round half-up to 9.
  return Math.round(Number(hw.toFixed(6)));
}

/** "± 9" text, or "± <1" for very tight intervals, or '' if none. */
export function plusMinusText(iv, { space = true } = {}) {
  const pm = plusMinus(iv);
  if (pm === null) return '';
  const sep = space ? ' ' : '';
  return pm === 0 ? `±${sep}<1` : `±${sep}${pm}`;
}

/** "53–70%" range text for an interval, or '' if none. */
export function rangeText(iv) {
  const s = safeInterval(iv);
  if (!s) return '';
  return `${points(s[0])}–${points(s[1])}%`;
}

/**
 * A probability GAP as percentage points, with enough decimals for small
 * gaps: 0.0038 -> "0.38 pts", 0.027 -> "2.7 pts", 0.31 -> "31 pts".
 * Used on the Cross-venue page, where most gaps are well under one point.
 */
export function gapPts(x) {
  if (!isNum(x)) return '–';
  const v = x * 100;
  const a = Math.abs(v);
  const digits = a < 1 ? 2 : a < 10 ? 1 : 0;
  return `${v.toFixed(digits).replace('-', '−')} pts`;
}

/**
 * Compact dollars: 1400 -> "$1.4k", 182000 -> "$182k", 2.5e6 -> "$2.5M".
 * Amounts under $1 keep cents (0.4 -> "$0.40") so a tiny cost is never shown
 * as "$0", which on the Attack lab would look the same as a free attack.
 */
export function dollars(x) {
  if (!isNum(x)) return '–';
  const a = Math.abs(x);
  if (a >= 1e6) return `$${trim(x / 1e6)}M`;
  if (a >= 1e3) return `$${trim(x / 1e3)}k`;
  if (a > 0 && a < 1) return `$${x.toFixed(2)}`;
  return `$${Math.round(x)}`;
}
function trim(v) {
  // one decimal below 10 ("1.4k"), none above ("182k")
  return Math.abs(v) < 10 ? v.toFixed(1).replace(/\.0$/, '') : Math.round(v).toString();
}

/** Plain number with thousands separators: 2140 -> "2,140". */
export function int(x) {
  return isNum(x) ? Math.round(x).toLocaleString('en-US') : '–';
}

/**
 * Generic statistic formatter for the Evidence page (Brier gaps, slopes…):
 * 3 decimals for small numbers, 2 otherwise. Uses a real minus sign.
 */
export function stat(x, digits) {
  if (!isNum(x)) return '–';
  const d = digits ?? (Math.abs(x) < 1 ? 3 : 2);
  return x.toFixed(d).replace('-', '−');
}

/** Same as stat() but with an explicit "+" on positive numbers. */
export function signedStat(x, digits) {
  if (!isNum(x)) return '–';
  return (x > 0 ? '+' : '') + stat(x, digits);
}

/** "2027-01-28T19:00:00Z" -> "28 Jan 2027". Returns '' for bad input. */
export function shortDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
}

/** "kalshi" -> "Kalshi". Known venue names get their proper spelling. */
export function venueName(v) {
  const known = { kalshi: 'Kalshi', polymarket: 'Polymarket', gemini: 'Gemini' };
  if (!v) return '';
  return known[String(v).toLowerCase()] ?? String(v).charAt(0).toUpperCase() + String(v).slice(1);
}
