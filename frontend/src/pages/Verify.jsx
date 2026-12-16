/**
 * Verify: check a sentence about a prediction market before publishing it.
 *
 * The user pastes a sentence ("Markets imply a 58% chance the Fed cuts rates
 * in March"), says which market it is about (venue + market id) and,
 * optionally, the probability and time the sentence states. The page POSTs
 * that to the API (POST {VITE_API_URL}/v1/verify, see src/lib/verify.js) and
 * draws the answer with <ClaimCheck>: verdict, each check, the live quote,
 * other venues, and suggested wording to copy.
 *
 * When there is no live answer (VITE_API_URL not set, the API is down, or it
 * returned an error) the page shows the worked examples from
 * public/data/verify_examples.json instead, each tagged "example data":
 *   { example: true, examples: [{ request: {...}, response: VERIFY RESULT }, ...] }
 *
 * State:
 *   form fields  what is typed (nothing is sent until "Check")
 *   live         { state: 'idle' | 'loading' | 'ok' | 'missing', data?, error?, claim? }
 * A request counter (`latest`) makes sure a slow, older answer can never
 * overwrite a newer one, and nothing updates after the page unmounts.
 *
 * To change the sentence the form starts with, edit DEFAULT_FORM below.
 */
import { useEffect, useId, useRef, useState } from 'react';
import BenchmarkSummary from '../components/BenchmarkSummary.jsx';
import ClaimCheck from '../components/ClaimCheck.jsx';
import ExampleTag, { isExampleData } from '../components/ExampleTag.jsx';
import LoadState from '../components/LoadState.jsx';
import { FILES, useJson } from '../lib/data.js';
import { NOT_CONFIGURED, VENUES, apiBase } from '../lib/live.js';
import { buildVerifyRequest, isVerifyResult, parsePercent, postVerify } from '../lib/verify.js';
import { venueName } from '../lib/format.js';

/** Starting values for the form (the Fed example from the product brief). */
export const DEFAULT_FORM = {
  claim: 'Markets imply a 58% chance the Fed cuts rates in March',
  venue: 'kalshi',
  marketId: 'KXFEDDECISION-27MAR-C25',
  statedPercent: '64',
  statedAsOf: '',
};

export default function Verify() {
  const formId = useId();
  const examples = useJson(FILES.verifyExamples);
  // Benchmark results (optional file; the section is simply left out if missing).
  const bench = useJson(FILES.benchmark);
  const [form, setForm] = useState(DEFAULT_FORM);
  const [live, setLive] = useState({ state: 'idle' });

  // Request bookkeeping: each submit gets a number; only the newest may set state.
  const latest = useRef(0);
  useEffect(
    () => () => {
      latest.current = -1; // unmounted: ignore any answer still in flight
    },
    [],
  );

  /** Update one form field (used by every input's onChange). */
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  async function onSubmit(e) {
    e.preventDefault(); // stay on the page; we POST with JavaScript instead
    const request = buildVerifyRequest(form);
    const id = ++latest.current;
    setLive({ state: 'loading' });
    const r = await postVerify(request);
    if (id !== latest.current) return; // a newer submit (or unmount) won
    setLive({ ...r, claim: request.claim ?? null });
  }

  /** "Use this example": copy an example's request into the form. */
  function fillFromExample(req) {
    setForm({
      claim: req?.claim ?? '',
      venue: VENUES.includes(req?.venue) ? req.venue : 'kalshi',
      marketId: req?.market_id ?? '',
      statedPercent: typeof req?.stated_probability === 'number' ? String(Math.round(req.stated_probability * 1000) / 10) : '',
      statedAsOf: '',
    });
    window.scrollTo?.(0, 0);
  }

  const percentBad = form.statedPercent.trim() !== '' && parsePercent(form.statedPercent) === null;
  const canSubmit = form.venue && form.marketId.trim() && !percentBad && live.state !== 'loading';
  const notConfigured = !apiBase();
  const exampleList =
    examples.state === 'ok' && Array.isArray(examples.data.examples)
      ? examples.data.examples.filter((x) => x && isVerifyResult(x.response))
      : [];
  const exampleTagged = examples.state === 'ok' && isExampleData(examples.data);

  return (
    <section aria-labelledby="verify-title" data-ready={examples.state !== 'loading' ? 'true' : undefined}>
      <h1 id="verify-title" className="page-title">
        Verify a sentence before you publish it
      </h1>
      <p className="lede">
        Paste a sentence that quotes a prediction market and say which market it is about. We check the number
        against the live price, how fresh the trading is, whether the price at the time you name matches, whether
        the market is still open, whether the contract really says what the sentence says, and what other venues
        show. You get a verdict and suggested wording you can copy.
      </p>

      {/* ---------- Form ---------- */}
      <form className="verify-form" onSubmit={onSubmit} aria-labelledby={`${formId}-legend`}>
        <h2 id={`${formId}-legend`} className="live-title">
          Your sentence
        </h2>
        <label className="verify-claim">
          <span>Sentence to check</span>
          <textarea rows={3} value={form.claim} onChange={set('claim')} placeholder="e.g. Markets imply a 58% chance the Fed cuts rates in March" />
        </label>
        <div className="verify-row">
          <label>
            <span>Venue</span>
            <select value={form.venue} onChange={set('venue')}>
              {VENUES.map((v) => (
                <option key={v} value={v}>
                  {venueName(v)}
                </option>
              ))}
            </select>
          </label>
          <label className="verify-id">
            <span>Market id</span>
            <input
              type="text"
              value={form.marketId}
              onChange={set('marketId')}
              placeholder="ticker, slug or id"
              spellCheck={false}
              autoCapitalize="off"
              autoComplete="off"
              required
            />
          </label>
          <label className="verify-pct">
            <span>Stated probability (%, optional)</span>
            <input
              type="text"
              inputMode="decimal"
              value={form.statedPercent}
              onChange={set('statedPercent')}
              placeholder="64"
              aria-invalid={percentBad || undefined}
            />
          </label>
          <label>
            <span>Stated time (your time zone, optional)</span>
            <input type="datetime-local" value={form.statedAsOf} onChange={set('statedAsOf')} />
          </label>
        </div>
        {percentBad && (
          <p className="live-error small" role="alert">
            Enter the probability as a percentage between 0 and 100, e.g. 64.
          </p>
        )}
        <div className="verify-actions">
          <button type="submit" disabled={!canSubmit}>
            {live.state === 'loading' ? 'Checking…' : 'Check'}
          </button>
          {notConfigured && (
            <span className="muted small" data-testid="verify-not-configured">
              The live API is not configured, so the examples below are shown instead. Run{' '}
              <code>uvicorn bars.api.app:app --port 8000</code> and start this site with{' '}
              <code>VITE_API_URL=http://localhost:8000 npm run dev</code> to check real sentences.
            </span>
          )}
        </div>
      </form>

      {/* ---------- Live result ---------- */}
      <div className="verify-result" aria-live="polite">
        {live.state === 'loading' && (
          <p className="muted" role="status">
            Checking against the live market…
          </p>
        )}
        {live.state === 'missing' && (
          <p className="live-error" role="alert" data-testid="verify-error">
            {live.error === NOT_CONFIGURED
              ? 'Could not check this sentence: the live API is not configured.'
              : `Could not check this sentence. ${live.error}`}{' '}
            Showing example checks instead.
          </p>
        )}
        {live.state === 'ok' && <ClaimCheck result={live.data} claim={live.claim} />}
      </div>

      {/* ---------- How well does it work? (claim benchmark) ---------- */}
      {bench.state === 'ok' && <BenchmarkSummary data={bench.data} />}

      {/* ---------- Examples (whenever there is no live answer) ---------- */}
      {live.state !== 'ok' && (
        <section className="verify-examples" aria-labelledby={`${formId}-ex`} data-testid="verify-examples">
          <div className="section-head">
            <h2 id={`${formId}-ex`}>Example checks</h2>
            {exampleTagged && <ExampleTag />}
          </div>
          {examples.state !== 'ok' ? (
            <LoadState result={examples} what="example checks" file="public/data/verify_examples.json" />
          ) : (
            <div className="claim-grid">
              {exampleList.map((x, i) => (
                <div key={i} className="claim-example">
                  <ClaimCheck result={x.response} claim={x.request?.claim ?? null} showExampleTag={exampleTagged} />
                  {x.request && (
                    <button type="button" className="link-btn" onClick={() => fillFromExample(x.request)}>
                      Put this example in the form
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </section>
  );
}
