/**
 * ClaimCheck: the result of checking one sentence about a prediction market
 * ("Markets imply a 58% chance the Fed cuts in March": one bucket quoted as any cut) against the live
 * market. Reusable: the Verify page uses it for both live answers and the
 * example file, and it can be dropped anywhere else (e.g. a CMS preview).
 *
 * Data: one VERIFY RESULT, the body of POST /v1/verify:
 *   { verdict: "ok" | "needs_correction" | "cannot_verify",
 *     headline: "one-sentence summary",
 *     checks: [{ id, label, status: "pass"|"warn"|"fail"|"unknown", detail }],
 *     market: { venue, id, title, rules, status, close_time, url },
 *     quote:  { last, bid, ask, mid, last_trade_age_hours, as_of },
 *     cross_venue: [{ venue, id, title, price, equivalence: "exact"|"unconfirmed"|"different", reasons: [] }],
 *     suggested_text: "...", as_of: "..." }
 *
 * What it shows (top to bottom):
 *   1. Verdict banner: icon + verdict WORDS + headline. Colour is a bonus;
 *      the words and icon carry the meaning (accessible without colour).
 *   2. The claim being checked (optional `claim` prop) and the market.
 *   3. The checks, one per line, each with a status icon + status word.
 *   4. The live quote (last / bid / ask / mid, last trade age).
 *   5. Other venues: price, whether the contract is the same, and why.
 *   6. Suggested wording, with a "Copy" button.
 *
 * Every field may be null or missing (the API can fail part-way); missing
 * parts are skipped or shown as "–", never as "NaN" or a crash.
 *
 * Props:
 *   result          the verify result (required; renders nothing if absent)
 *   claim           optional: the sentence that was checked, shown above the checks
 *   showExampleTag  optional: show the "example data" pill in the banner
 */
import { useEffect, useId, useRef, useState } from 'react';
import ExampleTag from './ExampleTag.jsx';
import { cents, hoursText, isNum, shortDate, utcText, venueName } from '../lib/format.js';

/** Verdict -> words + icon + CSS class. Edit the wording here. */
export const VERDICTS = {
  ok: { text: 'Checks out', icon: '✓', className: 'ok' },
  needs_correction: { text: 'Needs correction', icon: '!', className: 'fix' },
  cannot_verify: { text: 'Cannot verify', icon: '?', className: 'unknown' },
};

/** Check status -> words + icon. Unknown status strings fall back to "Unknown". */
export const STATUSES = {
  pass: { text: 'Pass', icon: '✓' },
  warn: { text: 'Warning', icon: '!' },
  fail: { text: 'Fail', icon: '✗' },
  unknown: { text: 'Unknown', icon: '?' },
};

/** Cross-venue equivalence -> plain words. */
const EQUIVALENCE = {
  exact: 'Same contract',
  unconfirmed: 'Match not confirmed',
  different: 'Different contract',
};

/** Market status -> plain words. */
const MARKET_STATUS = { open: 'Open', closed: 'Closed (no more trading)', settled: 'Settled' };

export default function ClaimCheck({ result, claim = null, showExampleTag = false }) {
  const titleId = useId();
  if (!result || typeof result !== 'object') return null;

  // Unknown verdict strings still render (as "cannot verify" styling) with the raw word.
  const v = VERDICTS[result.verdict] ?? { text: String(result.verdict ?? 'No verdict'), icon: '?', className: 'unknown' };
  const checks = Array.isArray(result.checks) ? result.checks.filter((c) => c && typeof c === 'object') : [];
  const xv = Array.isArray(result.cross_venue) ? result.cross_venue.filter((c) => c && typeof c === 'object') : [];
  const m = result.market && typeof result.market === 'object' ? result.market : null;

  return (
    <article className="claim-check" aria-labelledby={titleId} data-testid="claim-check" data-verdict={result.verdict}>
      {/* ---------- 1. Verdict banner ---------- */}
      <header className={`verdict-banner verdict-banner-${v.className}`} data-testid="verdict-banner">
        <span className="verdict-icon" aria-hidden="true">
          {v.icon}
        </span>
        <div>
          <h3 id={titleId} className="verdict-title">
            {v.text}
            {showExampleTag && (
              <>
                {' '}
                <ExampleTag />
              </>
            )}
          </h3>
          {result.headline && <p className="verdict-headline">{String(result.headline)}</p>}
        </div>
      </header>

      {/* ---------- 2. Claim + market ---------- */}
      {claim && (
        <p className="claim-text">
          <span className="muted small">Claim checked: </span>“{claim}”
        </p>
      )}
      {m && <MarketLine market={m} />}

      {/* ---------- 3. Checks ---------- */}
      {checks.length > 0 && (
        <ul className="check-list" aria-label="Checks">
          {checks.map((c, i) => {
            const s = STATUSES[c.status] ?? STATUSES.unknown;
            const status = STATUSES[c.status] ? c.status : 'unknown';
            return (
              <li key={c.id ?? i} className={`check check-${status}`} data-testid="check" data-check={c.id}>
                <span className="check-status">
                  <span className="check-icon" aria-hidden="true">
                    {s.icon}
                  </span>{' '}
                  {s.text}
                </span>
                <span className="check-body">
                  <strong>{c.label ?? c.id ?? 'Check'}</strong>
                  {c.detail && <span className="check-detail"> {String(c.detail)}</span>}
                </span>
              </li>
            );
          })}
        </ul>
      )}

      {/* ---------- 4. Quote ---------- */}
      <Quote quote={result.quote} />

      {/* ---------- 5. Other venues ---------- */}
      {xv.length > 0 && <CrossVenueRows rows={xv} />}

      {/* ---------- 6. Suggested wording ---------- */}
      {typeof result.suggested_text === 'string' && result.suggested_text && (
        <SuggestedText text={result.suggested_text} />
      )}

      {utcText(result.as_of) && <p className="muted small claim-asof">Checked {utcText(result.as_of)}</p>}
    </article>
  );
}

/* ------------------------------------------------------------------------ */

/** "Kalshi · KXFEDDECISION-27MAR-C25 · Open · closes 17 Mar 2027" + title link + rules. */
function MarketLine({ market: m }) {
  const status = MARKET_STATUS[m.status] ?? null;
  // Only link to http(s) URLs so a bad value can never become a javascript: link.
  const safeUrl = typeof m.url === 'string' && /^https?:\/\//.test(m.url) ? m.url : null;
  const title = m.title ?? m.id ?? 'Unknown market';
  return (
    <div className="claim-market">
      <p className="claim-market-meta muted small">
        {[venueName(m.venue), m.id, status, m.close_time ? `closes ${shortDate(m.close_time)}` : null]
          .filter(Boolean)
          .join(' · ')}
      </p>
      <p className="claim-market-title">
        {safeUrl ? (
          <a href={safeUrl} target="_blank" rel="noreferrer">
            {title}
          </a>
        ) : (
          title
        )}
      </p>
      {m.rules && (
        <details className="claim-rules">
          <summary>Settlement rules</summary>
          <p className="small">{String(m.rules)}</p>
        </details>
      )}
    </div>
  );
}

/** Last / bid / ask / mid in cents, plus last-trade age. Hidden when there is no quote at all. */
function Quote({ quote: q }) {
  if (!q || typeof q !== 'object') return null;
  const cells = [
    ['Last', cents(q.last)],
    ['Bid', cents(q.bid)],
    ['Ask', cents(q.ask)],
    ['Mid', cents(q.mid)],
    ['Last trade', isNum(q.last_trade_age_hours) ? `${hoursText(q.last_trade_age_hours)} ago` : '–'],
  ];
  return (
    <section className="claim-quote" aria-label="Live quote">
      <h4 className="claim-h">Live quote</h4>
      <dl className="quote-grid" data-testid="quote">
        {cells.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {utcText(q.as_of) && <p className="muted small">As of {utcText(q.as_of)}</p>}
    </section>
  );
}

/** Other venues listing the same (or a similar) question. */
function CrossVenueRows({ rows }) {
  return (
    <section className="claim-xv" aria-label="Other venues">
      <h4 className="claim-h">Other venues</h4>
      <ul className="xv-list">
        {rows.map((r, i) => {
          const eq = EQUIVALENCE[r.equivalence] ? r.equivalence : 'unconfirmed';
          const reasons = Array.isArray(r.reasons) ? r.reasons : [];
          return (
            <li key={`${r.venue}-${r.id ?? i}`} className="xv-row" data-testid="xv-row">
              <div className="xv-head">
                <strong>{venueName(r.venue) || 'Other venue'}</strong>
                <span className="xv-price">{cents(r.price)}</span>
                <span className={`xv-eq xv-eq-${eq}`}>{EQUIVALENCE[eq]}</span>
              </div>
              {r.title && <p className="small xv-title">{String(r.title)}</p>}
              {reasons.length > 0 && (
                <ul className="xv-reasons small muted">
                  {reasons.map((why, j) => (
                    <li key={j}>{String(why)}</li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/**
 * The suggested sentence with a Copy button. Uses the async Clipboard API;
 * if that is missing or refused (e.g. an insecure http:// page), the button
 * says so and the text stays selectable for a manual copy.
 */
function SuggestedText({ text }) {
  const [state, setState] = useState('idle'); // 'idle' | 'copied' | 'failed'
  const timer = useRef(null);
  // clear the "Copied" reset timer if the card unmounts first
  useEffect(() => () => clearTimeout(timer.current), []);

  async function copy() {
    try {
      if (!navigator?.clipboard?.writeText) throw new Error('no clipboard');
      await navigator.clipboard.writeText(text);
      setState('copied');
    } catch {
      setState('failed');
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setState('idle'), 2500);
  }

  return (
    <section className="claim-suggest" aria-label="Suggested wording">
      <h4 className="claim-h">Suggested wording</h4>
      <blockquote className="suggested-text" data-testid="suggested-text">
        {text}
      </blockquote>
      <button type="button" className="copy-btn" onClick={copy}>
        {state === 'copied' ? 'Copied' : 'Copy'}
      </button>
      {/* live region so screen readers hear the outcome of the click */}
      <span className="muted small copy-status" role="status">
        {state === 'copied' ? 'Copied to clipboard.' : state === 'failed' ? 'Could not copy; select the text instead.' : ''}
      </span>
    </section>
  );
}
