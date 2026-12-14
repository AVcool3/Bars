/**
 * Tiny scale helpers for the hand-written SVG charts (no chart library).
 *
 * A "scale" maps a data value to a pixel position:
 *     const x = linearScale([0, 1], [40, 600]);  x(0.5) -> 320
 * Ticks are "nice" round numbers that cover the domain.
 */

/** Linear map from domain [d0, d1] to range [r0, r1]. */
export function linearScale([d0, d1], [r0, r1]) {
  const span = d1 - d0 || 1; // avoid divide-by-zero on a flat domain
  const f = (v) => r0 + ((v - d0) / span) * (r1 - r0);
  f.domain = [d0, d1];
  f.range = [r0, r1];
  return f;
}

/** Log10 map (values must be > 0). Used for dollar axes on the Attack lab. */
export function logScale([d0, d1], [r0, r1]) {
  const l0 = Math.log10(d0);
  const l1 = Math.log10(d1);
  const span = l1 - l0 || 1;
  const f = (v) => r0 + ((Math.log10(v) - l0) / span) * (r1 - r0);
  f.domain = [d0, d1];
  f.range = [r0, r1];
  return f;
}

/**
 * Round tick values covering [min, max], roughly `count` of them.
 * Classic 1-2-5 step rule: the raw step is rounded to the nearest of
 * 1, 2, 5 or 10 times a power of ten.
 */
export function niceTicks(min, max, count = 5) {
  if (!(max > min)) return [min];
  const raw = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  const step = (norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10) * mag;
  const start = Math.ceil(min / step - 1e-9) * step;
  const ticks = [];
  for (let v = start; v <= max + step * 1e-9; v += step) {
    ticks.push(Number(v.toFixed(12))); // strip float noise like 0.30000000000000004
  }
  return ticks;
}

/** Extend [min, max] outwards to the nearest nice ticks, so bars/whiskers never touch the edge. */
export function niceDomain(min, max, count = 5) {
  if (!(max > min)) return [min - 1, max + 1];
  const t = niceTicks(min, max, count);
  const step = t.length > 1 ? t[1] - t[0] : (max - min) / count;
  const lo = t[0] > min ? t[0] - step : t[0];
  const hi = t[t.length - 1] < max ? t[t.length - 1] + step : t[t.length - 1];
  return [Number(lo.toFixed(12)), Number(hi.toFixed(12))];
}

/** Powers of ten inside [min, max] (for log axes): 1e3, 1e4, 1e5… */
export function logTicks(min, max) {
  const out = [];
  for (let e = Math.floor(Math.log10(min)); e <= Math.ceil(Math.log10(max)); e++) {
    const v = 10 ** e;
    if (v >= min * 0.999 && v <= max * 1.001) out.push(v);
  }
  return out;
}
