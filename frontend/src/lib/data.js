/**
 * Data loading for every page.
 *
 * The site is static: each page reads one JSON file from `public/data/`
 * (copied as-is into `dist/data/` by `vite build`). To point the site at a
 * different place, e.g. the live API, set VITE_DATA_BASE when building:
 *
 *     VITE_DATA_BASE=https://api.example.com/static/ npm run build
 *
 * loadJson() never throws. It always resolves to one of
 *   { state: 'ok',      data }   file loaded and parsed
 *   { state: 'pending', data }   file exists but says status "pending"
 *   { state: 'missing', error }  404, network error, or not JSON
 * so pages only need a switch on `state`.
 */
import { useEffect, useState } from 'react';

/** Folder that holds the JSON files. Ends with a slash. */
export const DATA_BASE = (() => {
  const fromEnv = import.meta.env?.VITE_DATA_BASE;
  if (fromEnv) return fromEnv.endsWith('/') ? fromEnv : `${fromEnv}/`;
  // BASE_URL is './' (see vite.config.js), so this resolves next to index.html.
  return `${import.meta.env?.BASE_URL ?? '/'}data/`;
})();

/** File names, so they are not scattered as strings around the pages. */
export const FILES = {
  examples: 'examples.json',
  // Verify page: three example claim checks (ok / needs_correction /
  // cannot_verify), shown whenever the live POST /v1/verify is unavailable.
  verifyExamples: 'verify_examples.json',
  phase0: 'phase0_results.json',
  attacks: 'attacks.json',
  // Cross-venue page: Kalshi vs Polymarket on the same questions
  // (written by scripts/record_cross_venue.py --summarize).
  crossVenue: 'cross_venue.json',
  // Optional second check on the Evidence page (scripts/run_election2024.py).
  // Often absent; the page then simply leaves that section out.
  election2024: 'election2024.json',
  // Optional third check (scripts/run_extension2025.py, deviation D7): the frozen
  // grade on Jan 2025 - Mar 2026 markets, pooled with the Phase 0 test set.
  extension2025: 'extension2025.json',
  // Optional fourth check (scripts/xv_stage4.py, Study 2): the cross-venue
  // agreement grade XV1 on matched Kalshi/Polymarket questions.
  study2: 'xv_study2.json',
  // Optional fifth check (scripts/run_forecast_model.py, Study 3): a model trained
  // on 2025-Q1 2026 markets to adjust prices, scored once on Apr-Dec 2026.
  forecastModel: 'forecast_model.json',
  // Verify page: claim-benchmark results (scripts/bench_site.py, reports/BENCHMARK.md).
  benchmark: 'benchmark.json',
};

/**
 * Fetch and parse one JSON file. See the header comment for the result shape.
 * @param {string} name file name inside DATA_BASE (or a full URL)
 * @param {typeof fetch} [fetchImpl] injectable for tests
 */
export async function loadJson(name, fetchImpl = globalThis.fetch) {
  const url = /^https?:|^\//.test(name) ? name : DATA_BASE + name;
  let res;
  try {
    // no-cache: when the backend rewrites a file we want the new numbers.
    res = await fetchImpl(url, { cache: 'no-cache' });
  } catch (err) {
    return { state: 'missing', error: `Could not reach ${url} (${err?.message ?? err})` };
  }
  if (!res || !res.ok) {
    return { state: 'missing', error: `${url} returned HTTP ${res?.status ?? '?'}` };
  }
  let data;
  try {
    // The Vite dev server answers unknown paths with index.html (HTTP 200),
    // so a "successful" response may still be HTML. Parsing catches that.
    data = await res.json();
  } catch {
    return { state: 'missing', error: `${url} is not valid JSON` };
  }
  if (!data || typeof data !== 'object') {
    return { state: 'missing', error: `${url} is empty` };
  }
  if (data.status === 'pending') return { state: 'pending', data };
  return { state: 'ok', data };
}

/**
 * React hook wrapper around loadJson(). Returns { state: 'loading' } first.
 * The `cancelled` flag stops a slow response from updating an unmounted page.
 */
export function useJson(name) {
  const [result, setResult] = useState({ state: 'loading' });
  useEffect(() => {
    let cancelled = false;
    setResult({ state: 'loading' });
    loadJson(name).then((r) => {
      if (!cancelled) setResult(r);
    });
    return () => {
      cancelled = true;
    };
  }, [name]);
  return result;
}
