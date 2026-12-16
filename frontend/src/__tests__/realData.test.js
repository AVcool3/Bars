// Contract checks for the REAL data files in public/data/ (written by the
// Python backend). These tests check only the SHAPE, never particular
// values, so they keep passing when the backend writes new results:
//   - the file is strict JSON (JSON.parse rejects NaN / Infinity, which
//     Python's json.dumps writes by default; the backend must write null),
//   - every number anywhere in the file is finite (or the field is null),
//   - the keys each page reads are present.
// Optional files (election2024.json) are checked only if they exist.
// The page tests use the example fixtures in src/__tests__/fixtures/ instead.
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';

const DIR = path.resolve(__dirname, '../../public/data');
const exists = (f) => fs.existsSync(path.join(DIR, f));

/** Read + strictly parse one file; a NaN/Infinity token makes this throw. */
function readStrict(f) {
  const text = fs.readFileSync(path.join(DIR, f), 'utf8');
  return JSON.parse(text);
}

/** Paths ("by_grade.grade_v0[2].ci[0]") of every number that is not finite. */
function badNumbers(value, where = '$') {
  if (typeof value === 'number') return Number.isFinite(value) ? [] : [where];
  if (Array.isArray(value)) return value.flatMap((v, i) => badNumbers(v, `${where}[${i}]`));
  if (value && typeof value === 'object') return Object.entries(value).flatMap(([k, v]) => badNumbers(v, `${where}.${k}`));
  return [];
}

/** Expect `obj` to have every key in `keys` (value may be null). */
function expectKeys(obj, keys, label) {
  const missing = keys.filter((k) => !(obj && typeof obj === 'object' && k in obj));
  expect(missing, `${label} is missing keys`).toEqual([]);
}

/** A number or null (what the backend writes for NaN). */
const numOrNull = (v) => v === null || (typeof v === 'number' && Number.isFinite(v));

const FILES = {
  'examples.json': (d) => {
    expect(Array.isArray(d.markets)).toBe(true);
    for (const m of d.markets) {
      expectKeys(m, ['market', 'price', 'grade', 'grade_meaning', 'score', 'historical_frequency', 'move_interval_24h', 'features', 'sources', 'consensus', 'disagreement', 'as_of', 'warnings'], 'market');
      expect([null, 'A', 'B', 'C', 'D']).toContain(m.grade);
      for (const s of m.sources) expectKeys(s, ['name', 'kind', 'price', 'interval', 'grade'], 'source');
    }
  },
  'verify_examples.json': (d) => {
    expect(Array.isArray(d.examples)).toBe(true);
    for (const x of d.examples) {
      expectKeys(x, ['request', 'response'], 'verify example');
      expectKeys(x.response, ['verdict', 'headline', 'checks', 'market', 'quote', 'cross_venue', 'suggested_text', 'as_of'], 'verify response');
      for (const c of x.response.checks) expectKeys(c, ['id', 'label', 'status', 'detail'], 'check');
    }
  },
  'phase0_results.json': (d) => {
    expectKeys(d, ['status', 'n_markets', 'hypotheses', 'by_grade', 'permutation', 'reliability', 'coverage', 'by_category', 'notes'], 'phase0');
    for (const h of d.hypotheses) {
      expectKeys(h, ['id', 'title', 'estimate', 'ci', 'passed'], `hypothesis ${h.id}`);
      expect([true, false, null]).toContain(h.passed);
      expect(numOrNull(h.estimate)).toBe(true);
      if ('mde' in h) expect(numOrNull(h.mde)).toBe(true);
    }
    const ph = d.permutation?.null_hist;
    if (ph) expect(ph.counts.length).toBe(ph.edges.length - 1);
    for (const r of d.by_category) expectKeys(r, ['category', 'n'], 'by_category row');
  },
  'attacks.json': (d) => {
    expectKeys(d, ['status', 'attacks'], 'attacks');
    for (const a of d.attacks) {
      expectKeys(a, ['attack', 'depth_usd', 'budget_usd', 'price_move', 'cost_usd', 'grade_before', 'grade_after', 'detected'], 'attack row');
    }
  },
  'cross_venue.json': (d) => {
    expectKeys(d, ['snapshots', 'pairs', 'hours', 'mean_abs_gap', 'crossed_share', 'gap_persistence_corr', 'by_price_band', 'notes'], 'cross_venue');
    for (const b of d.by_price_band) {
      expectKeys(b, ['band', 'n', 'mean_abs_gap', 'p90_abs_gap', 'crossed_share', 'k_spread', 'p_spread'], 'price band');
    }
    for (const c of d.by_category ?? []) expectKeys(c, ['category', 'n', 'mean_abs_gap', 'crossed_share'], 'category');
  },
  'election2024.json': (d) => {
    expectKeys(d, ['n', 'events', 'grade_counts', 'hypotheses', 'by_grade', 'coverage'], 'election2024');
    for (const h of d.hypotheses) expectKeys(h, ['id', 'title', 'estimate', 'ci', 'passed'], `hypothesis ${h.id}`);
  },
};
const OPTIONAL = new Set(['election2024.json']);

describe('real files in public/data match their contracts', () => {
  for (const [file, check] of Object.entries(FILES)) {
    const run = exists(file) || !OPTIONAL.has(file) ? it : it.skip;
    run(`${file}: strict JSON, finite numbers, required keys`, () => {
      const d = readStrict(file);
      expect(d && typeof d === 'object').toBe(true);
      expect(badNumbers(d)).toEqual([]);
      check(d);
    });
  }
});
