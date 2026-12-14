// Tests for the data loader (src/lib/data.js): it must never throw, and must
// classify every outcome as ok / pending / missing.
import { describe, expect, it, vi } from 'vitest';
import { loadJson, DATA_BASE } from '../lib/data.js';
import fs from 'node:fs';
import path from 'node:path';

const res = (status, body, { badJson = false } = {}) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => {
    if (badJson) throw new SyntaxError('Unexpected token <');
    return body;
  },
});

describe('loadJson', () => {
  it('returns ok with data', async () => {
    const f = vi.fn(async () => res(200, { status: 'final', x: 1 }));
    const r = await loadJson('phase0_results.json', f);
    expect(r).toEqual({ state: 'ok', data: { status: 'final', x: 1 } });
    expect(f).toHaveBeenCalledWith(`${DATA_BASE}phase0_results.json`, expect.any(Object));
  });

  it('returns pending for status "pending"', async () => {
    const r = await loadJson('x.json', async () => res(200, { status: 'pending' }));
    expect(r.state).toBe('pending');
  });

  it('returns missing on 404', async () => {
    const r = await loadJson('x.json', async () => res(404, null));
    expect(r.state).toBe('missing');
    expect(r.error).toMatch(/404/);
  });

  it('returns missing on network error', async () => {
    const r = await loadJson('x.json', async () => {
      throw new TypeError('Failed to fetch');
    });
    expect(r.state).toBe('missing');
  });

  it('returns missing when the server sends HTML instead of JSON (Vite dev fallback)', async () => {
    const r = await loadJson('x.json', async () => res(200, null, { badJson: true }));
    expect(r.state).toBe('missing');
  });

  it('returns missing on empty JSON (null)', async () => {
    const r = await loadJson('x.json', async () => res(200, null));
    expect(r.state).toBe('missing');
  });
});

// The example fixtures the page tests use (src/__tests__/fixtures/). The real
// files in public/data/ are checked in realData.test.js.
describe('test fixtures match the data contracts', () => {
  const dir = path.resolve(__dirname, 'fixtures');
  const read = (f) => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));

  it('examples.json has example:true and well-formed markets', () => {
    const ex = read('examples.json');
    expect(ex.example).toBe(true);
    expect(ex.markets.length).toBeGreaterThanOrEqual(5);
    for (const m of ex.markets) {
      expect(m.market).toHaveProperty('venue');
      expect(m.market).toHaveProperty('title');
      expect(['A', 'B', 'C', 'D']).toContain(m.grade);
      expect(Array.isArray(m.sources)).toBe(true);
      for (const k of ['price', 'score', 'interval_90', 'move_interval_24h', 'features', 'consensus', 'disagreement', 'as_of', 'warnings']) {
        expect(m).toHaveProperty(k);
      }
    }
  });

  it('phase0_results.json has every top-level key', () => {
    const p = read('phase0_results.json');
    for (const k of ['status', 'generated_at', 'preregistration', 'n_markets', 'hypotheses', 'by_grade', 'permutation', 'reliability', 'coverage', 'by_category', 'notes']) {
      expect(p).toHaveProperty(k);
    }
    expect(p.permutation.null_hist.counts.length).toBe(p.permutation.null_hist.edges.length - 1);
  });

  it('cross_venue.json has every key and well-formed price bands', () => {
    const c = read('cross_venue.json');
    for (const k of ['snapshots', 'pairs', 'hours', 'mean_abs_gap', 'crossed_share', 'gap_persistence_corr', 'by_price_band', 'notes']) {
      expect(c).toHaveProperty(k);
    }
    for (const b of c.by_price_band) {
      for (const k of ['band', 'n', 'mean_abs_gap', 'p90_abs_gap', 'crossed_share', 'k_spread', 'p_spread']) {
        expect(b).toHaveProperty(k);
      }
    }
  });

  it('attacks.json rows have every field', () => {
    const a = read('attacks.json');
    for (const row of a.attacks) {
      for (const k of ['attack', 'depth_usd', 'budget_usd', 'price_move', 'cost_usd', 'grade_before', 'grade_after', 'detected']) {
        expect(row).toHaveProperty(k);
      }
    }
  });
});
