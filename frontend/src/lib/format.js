/**
 * Small formatting + math helpers shared by every component.
 *
 * Everything in the data files is a probability in [0, 1]. The UI shows
 * percentages ("62%"), ranges ("52–68%") and gaps in percentage points
 * ("7 points"). Keep all rounding rules here so they stay consistent across
 * the site.
 *
 * Deliberately missing: a "plus or minus 9" formatter. Ranges are often
 * lopsided around the price (52–68% around 62%), so the site always prints
 * both ends of a range instead.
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

/** "53–70%" range text for an interval, or '' if none. */
export function rangeText(iv) {
  const s = safeInterval(iv);
  if (!s) return '';
  return `${points(s[0])}–${points(s[1])}%`;
}

/**
 * A probability gap as short text: 0.07 -> "7 points", 0.035 -> "3.5 points",
 * 0.004 -> "0.4 points" (one decimal at most, trailing ".0" dropped). Used by
 * the disagreement badge, where the gap is max − min of the source prices.
 */
export function pointsText(x) {
  if (!isNum(x)) return '–';
  // *1000 then /10 rounds to one decimal without 0.07*100 = 7.000000000000001 noise
  const v = Math.round(Math.abs(x) * 1000) / 10;
  const s = v.toFixed(1).replace(/\.0$/, '');
  return `${s} ${s === '1' ? 'point' : 'points'}`;
}

/** A price in cents, the way binary contracts are quoted: 0.57 -> "57¢". '–' for null. */
export function cents(p) {
  if (!isNum(p)) return '–';
  return `${Math.round(clamp(p) * 100)}¢`;
}

/** An age in hours as friendly text: 0.2 -> "12 min", 3.4 -> "3.4 h", 61.5 -> "2.6 days". */
export function hoursText(h) {
  if (!isNum(h)) return '–';
  if (h < 1) return `${Math.round(h * 60)} min`;
  if (h < 48) return `${h.toFixed(1)} h`;
  return `${(h / 24).toFixed(1)} days`;
}

/**
 * "2026-12-14T09:00:00Z" -> "2026-12-14 09:00 UTC", or '' when missing or
 * unparseable. (A bad date would otherwise make toISOString() throw and blank
 * the page.)
 */
export function utcText(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : `${d.toISOString().slice(0, 16).replace('T', ' ')} UTC`;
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

/** Full dollars with separators: 500000 -> "$500,000" (no k/M shortening). */
export function dollarsFull(x) {
  if (!isNum(x)) return '–';
  return `$${Math.round(x).toLocaleString('en-US')}`;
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
