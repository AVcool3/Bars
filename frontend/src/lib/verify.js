/**
 * Talking to the claim-verification endpoint of the Error Bars API:
 *
 *     POST {VITE_API_URL}/v1/verify
 *     body: { claim, venue, market_id, stated_probability, stated_as_of }
 *
 * Only `venue` and `market_id` are required; the others are left out of the
 * body when empty. The response is a VERIFY RESULT (rendered by
 * <ClaimCheck>, see src/components/ClaimCheck.jsx):
 *
 *   { verdict: "ok" | "needs_correction" | "cannot_verify",
 *     headline, checks: [{ id, label, status, detail }], market, quote,
 *     cross_venue: [...], suggested_text, as_of }
 *
 * The API base comes from VITE_API_URL exactly like the Live box
 * (apiBase() in live.js). Like loadReliability(), postVerify() never throws:
 *   { state: 'ok', data }        a verify result came back
 *   { state: 'missing', error }  not configured, network error, HTTP error,
 *                                or the body was not a verify result
 * The Verify page shows the example file (public/data/verify_examples.json)
 * whenever it has no live answer.
 */
import { NOT_CONFIGURED, apiBase } from './live.js';

/** Full URL of the verify endpoint for an API base ("http://h" -> "http://h/v1/verify"). */
export function verifyUrl(base) {
  return `${base}/v1/verify`;
}

/**
 * Turn the raw form values into the request body.
 *  - strings are trimmed; empty optional fields are left out entirely;
 *  - `statedPercent` is what the user typed in the "%" box ("64", "64%",
 *    "64.5"); it becomes stated_probability 0.64. Out-of-range or
 *    non-numeric input is dropped (the form shows a hint instead);
 *  - `statedAsOf` is a datetime-local value ("2026-12-16T15:00", read in the
 *    browser's time zone) or a full ISO string; it is sent as UTC ISO.
 */
export function buildVerifyRequest({ claim, venue, marketId, statedPercent, statedAsOf }) {
  const body = { venue: String(venue ?? '').trim(), market_id: String(marketId ?? '').trim() };
  const c = String(claim ?? '').trim();
  if (c) body.claim = c;
  const p = parsePercent(statedPercent);
  if (p !== null) body.stated_probability = p;
  const t = String(statedAsOf ?? '').trim();
  if (t) {
    const d = new Date(t);
    if (!Number.isNaN(d.getTime())) body.stated_as_of = d.toISOString().replace('.000Z', 'Z');
  }
  return body;
}

/**
 * "64" / "64%" / " 64.5 " -> 0.64 / 0.64 / 0.645. Always read as a PERCENT,
 * so "0.64" means 0.64% (0.0064). Returns null for blank, non-numeric or
 * out-of-range (outside 0–100) input.
 */
export function parsePercent(v) {
  const s = String(v ?? '').trim().replace(/%$/, '').trim();
  if (!s) return null;
  const n = Number(s);
  if (!Number.isFinite(n) || n < 0 || n > 100) return null;
  // round to 4 decimals so 64.5 / 100 does not come out as 0.6450000000000001
  return Math.round(n * 100) / 10000;
}

/** True when `d` looks like a verify result (has a verdict string and a checks list). */
export function isVerifyResult(d) {
  return Boolean(d && typeof d === 'object' && typeof d.verdict === 'string' && Array.isArray(d.checks));
}

/**
 * POST a verify request. Never throws (see header).
 * @param {object} request  body from buildVerifyRequest()
 * @param {{ base?: string, fetchImpl?: typeof fetch }} [opts] injectable for tests
 */
export async function postVerify(request, { base = apiBase(), fetchImpl = globalThis.fetch } = {}) {
  if (!base) return { state: 'missing', error: NOT_CONFIGURED };
  if (!request?.venue || !request?.market_id) return { state: 'missing', error: 'Enter a venue and a market id' };

  const url = verifyUrl(base);
  let res;
  try {
    res = await fetchImpl(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
      cache: 'no-store', // live data: never reuse a cached answer
    });
  } catch (err) {
    return { state: 'missing', error: `Could not reach the API at ${base} (${err?.message ?? err})` };
  }

  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }

  if (!res || !res.ok) {
    return { state: 'missing', error: `API returned HTTP ${res?.status ?? '?'}${detailText(body?.detail)}` };
  }
  if (!isVerifyResult(body)) {
    return { state: 'missing', error: `${url} did not return a verification result` };
  }
  return { state: 'ok', data: body };
}

/**
 * FastAPI's error `detail` is a string for HTTPException, but a LIST of
 * {loc, msg} objects for request-validation errors (HTTP 422). Turn either
 * into ": text" (or '' when there is nothing useful).
 */
function detailText(detail) {
  if (typeof detail === 'string') return `: ${detail}`;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => (d && typeof d === 'object' ? [Array.isArray(d.loc) ? d.loc.slice(-1)[0] : null, d.msg].filter(Boolean).join(': ') : String(d)))
      .filter(Boolean);
    return msgs.length ? `: ${msgs.join('; ')}` : '';
  }
  return '';
}
