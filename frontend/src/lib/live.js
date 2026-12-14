/**
 * Live data from the Error Bars API (the FastAPI backend in bars/api/app.py).
 *
 * Everything else on the site reads static JSON files (see data.js). This
 * file is the one place that talks to the running API, for the "Live" box
 * on the Home page:
 *
 *     GET {VITE_API_URL}/v1/reliability?venue=kalshi&id=KXPRESNOMD-28-GNEW
 *
 * which returns one RELIABILITY object (the same shape as each entry of
 * public/data/examples.json `markets[]`, so it can go straight into <OddsBars>).
 *
 * Where the API lives: set VITE_API_URL when starting the dev server or
 * building, e.g.
 *
 *     uvicorn bars.api.app:app --port 8000                 # terminal 1 (repo root)
 *     VITE_API_URL=http://localhost:8000 npm run dev       # terminal 2 (frontend/)
 *
 * A trailing slash is fine ("http://localhost:8000/" works too). When the
 * variable is not set, the hook does not fetch anything and returns
 * { state: 'missing', error: 'VITE_API_URL not set' }.
 *
 * Like loadJson() in data.js, nothing here ever throws. Results are always one of
 *   { state: 'loading' }                      first request in flight
 *   { state: 'ok', data, fetchedAt }          RELIABILITY object received
 *   { state: 'missing', error }               not configured, network error,
 *                                             HTTP error, or not JSON
 * plus, after a failed auto-refresh that still has older data to show:
 *   { state: 'ok', data, fetchedAt, stale: true, error }
 */
import { useEffect, useState } from 'react';

/** The venues the API accepts (must match VENUES in bars/api/app.py). */
export const VENUES = ['kalshi', 'polymarket', 'gemini'];

/** How often the Live box re-asks the API when auto-refresh is on. */
export const REFRESH_MS = 60_000;

/** Error text used when VITE_API_URL is missing (the Live box checks for it). */
export const NOT_CONFIGURED = 'VITE_API_URL not set';

/**
 * The API base URL from VITE_API_URL, with any trailing slashes removed, or
 * '' when it is not set. Read at call time (not once at import) so tests can
 * change it with vi.stubEnv().
 */
export function apiBase() {
  const raw = import.meta.env?.VITE_API_URL;
  return typeof raw === 'string' ? raw.trim().replace(/\/+$/, '') : '';
}

/**
 * Full URL for one market. The id is URL-encoded because Polymarket ids can
 * be slugs and Kalshi tickers can contain characters like "." or "+".
 */
export function reliabilityUrl(base, venue, id) {
  const q = `venue=${encodeURIComponent(venue)}&id=${encodeURIComponent(id)}`;
  return `${base}/v1/reliability?${q}`;
}

/**
 * Fetch one RELIABILITY object. Never throws (see the header comment).
 * @param {string} venue  'kalshi' | 'polymarket' | 'gemini'
 * @param {string} id     market id / ticker / slug on that venue
 * @param {{ base?: string, fetchImpl?: typeof fetch }} [opts] injectable for tests
 */
export async function loadReliability(venue, id, { base = apiBase(), fetchImpl = globalThis.fetch } = {}) {
  if (!base) return { state: 'missing', error: NOT_CONFIGURED };
  if (!venue || !String(id ?? '').trim()) return { state: 'missing', error: 'Enter a venue and a market id' };

  const url = reliabilityUrl(base, venue, String(id).trim());
  let res;
  try {
    // no-store: this is live data, never reuse a cached answer.
    res = await fetchImpl(url, { cache: 'no-store' });
  } catch (err) {
    return { state: 'missing', error: `Could not reach the API at ${base} (${err?.message ?? err})` };
  }

  // Parse the body once, whether or not the status is OK: FastAPI puts the
  // reason for an error in {"detail": "..."}, which is worth showing.
  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }

  if (!res || !res.ok) {
    const detail = typeof body?.detail === 'string' ? `: ${body.detail}` : '';
    return { state: 'missing', error: `API returned HTTP ${res?.status ?? '?'}${detail}` };
  }
  if (!body || typeof body !== 'object') {
    return { state: 'missing', error: `${url} did not return JSON` };
  }
  return { state: 'ok', data: body, fetchedAt: new Date().toISOString() };
}

/**
 * React hook: the live RELIABILITY object for one market.
 *
 *   const result = useReliability('kalshi', 'KXPRESNOMD-28-GNEW', { refreshMs: REFRESH_MS });
 *
 * - Fetches when `venue` or `id` change (pass the SUBMITTED values from a
 *   form, not every keystroke, or it will fetch while the user types).
 * - `refreshMs` > 0 re-fetches on that interval. During a refresh the old
 *   data stays on screen (no flash back to "Loading…"); if a refresh fails,
 *   the old data is kept and marked `stale: true` with the error.
 * - `base` overrides VITE_API_URL (mainly for tests).
 */
export function useReliability(venue, id, { refreshMs = 0, base } = {}) {
  const [result, setResult] = useState({ state: 'loading' });
  const apiUrl = base ?? apiBase();

  useEffect(() => {
    // Not configured: answer immediately, no network request, no timer.
    if (!apiUrl) {
      setResult({ state: 'missing', error: NOT_CONFIGURED });
      return undefined;
    }

    // `cancelled` stops a slow response from updating a component that has
    // since unmounted or moved on to another market (same idea as useJson).
    let cancelled = false;
    setResult({ state: 'loading' });

    const run = () =>
      loadReliability(venue, id, { base: apiUrl }).then((r) => {
        if (cancelled) return;
        setResult((prev) =>
          // a failed refresh keeps the last good data, flagged as stale
          r.state !== 'ok' && prev.state === 'ok' && prev.data
            ? { ...prev, stale: true, error: r.error }
            : r,
        );
      });

    run();
    const timer = refreshMs > 0 ? setInterval(run, refreshMs) : null;
    return () => {
      cancelled = true;
      if (timer) clearInterval(timer);
    };
  }, [venue, id, refreshMs, apiUrl]);

  return result;
}
