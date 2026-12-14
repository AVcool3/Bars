/**
 * LiveBox: look up any market on the running API and draw it with <OddsBars>.
 *
 * Shown on the Home page under the intro. It has:
 *   1. a small form: venue <select>, market id <input>, "Look up" button and
 *      an "auto-refresh every 60 s" checkbox;
 *   2. the result: <OddsBars> for the market (its footer already lists the
 *      API's `warnings[]` with a warning icon), "Loading…", or the error.
 *
 * Data: useReliability() in src/lib/live.js, which calls
 *   GET {VITE_API_URL}/v1/reliability?venue=…&id=…
 * If VITE_API_URL is not set (the normal case for the static site), the box
 * shows one line explaining how to start the API locally instead.
 *
 * Why two copies of venue/id: `draft*` follows what the user types; the
 * `query` is only updated on submit. The hook only sees `query`, so it fetches
 * once per "Look up", not on every keystroke.
 *
 * To change the market the form starts with, edit DEFAULT_QUERY below.
 */
import { useId, useState } from 'react';
import OddsBars from './OddsBars.jsx';
import { NOT_CONFIGURED, REFRESH_MS, VENUES, useReliability } from '../lib/live.js';
import { venueName } from '../lib/format.js';

/**
 * Starting values for the form. KXPRESNOMD-28-GNEW is Kalshi's "Gavin Newsom
 * wins the 2028 Democratic nomination" contract; it is also listed on
 * Polymarket, so the card shows a second source and a consensus.
 */
export const DEFAULT_QUERY = { venue: 'kalshi', id: 'KXPRESNOMD-28-GNEW' };

/** Hint for each venue's id format, shown as the input placeholder. */
const ID_HINT = {
  kalshi: 'market ticker, e.g. KXFEDDECISION-27JAN-C25',
  polymarket: 'market slug or condition id',
  gemini: 'market symbol',
};

export default function LiveBox({ initial = DEFAULT_QUERY }) {
  const formId = useId();
  // what is currently typed in the form
  const [draftVenue, setDraftVenue] = useState(initial.venue);
  const [draftId, setDraftId] = useState(initial.id);
  // what was last submitted (this is what gets fetched)
  const [query, setQuery] = useState(initial);
  const [autoRefresh, setAutoRefresh] = useState(false);

  const result = useReliability(query.venue, query.id, { refreshMs: autoRefresh ? REFRESH_MS : 0 });
  const notConfigured = result.state === 'missing' && result.error === NOT_CONFIGURED;

  function onSubmit(e) {
    e.preventDefault(); // stay on the page; we fetch with JavaScript instead
    setQuery({ venue: draftVenue, id: draftId.trim() });
  }

  return (
    <section className="live-box" aria-labelledby={`${formId}-title`} data-testid="live-box">
      <h2 id={`${formId}-title`} className="live-title">
        Live: look up a market
      </h2>

      {/* ---------- 1. Form ---------- */}
      <form className="live-form" onSubmit={onSubmit}>
        <label>
          <span>Venue</span>
          <select value={draftVenue} onChange={(e) => setDraftVenue(e.target.value)}>
            {VENUES.map((v) => (
              <option key={v} value={v}>
                {venueName(v)}
              </option>
            ))}
          </select>
        </label>
        <label className="live-id">
          <span>Market id</span>
          <input
            type="text"
            value={draftId}
            onChange={(e) => setDraftId(e.target.value)}
            placeholder={ID_HINT[draftVenue]}
            spellCheck={false}
            autoCapitalize="off"
            autoComplete="off"
          />
        </label>
        <button type="submit" disabled={!draftId.trim()}>
          Look up
        </button>
        <label className="live-refresh">
          <input type="checkbox" checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} />
          <span>Auto-refresh every {REFRESH_MS / 1000} s</span>
        </label>
      </form>

      {/* ---------- 2. Result ---------- */}
      <div className="live-result" aria-live="polite">
        {notConfigured ? (
          <p className="muted small" data-testid="live-not-configured">
            The live API is not configured. To try it locally, run <code>uvicorn bars.api.app:app --port 8000</code>{' '}
            in the repository root, then start this site with <code>VITE_API_URL=http://localhost:8000 npm run dev</code>.
          </p>
        ) : result.state === 'loading' ? (
          <p className="muted small" role="status">
            Asking the API about {query.id}…
          </p>
        ) : result.state === 'missing' ? (
          <p className="live-error" role="alert" data-testid="live-error">
            Could not load {venueName(query.venue)} market <code>{query.id}</code>. {result.error}
          </p>
        ) : (
          <>
            <OddsBars market={result.data} />
            <p className="muted small live-status">
              {result.stale ? (
                <>Showing the last good answer; the latest refresh failed ({result.error}). </>
              ) : null}
              Fetched {timeText(result.fetchedAt)}
              {autoRefresh && ' · refreshing every minute'}
            </p>
          </>
        )}
      </div>
    </section>
  );
}

/** "2026-12-14T09:03:12.000Z" -> "09:03:12" in the viewer's local time. */
function timeText(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? 'just now' : `at ${d.toLocaleTimeString()}`;
}
