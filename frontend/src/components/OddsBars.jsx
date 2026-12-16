/**
 * OddsBars: the "forest plot" card for one market. This is the core component.
 *
 * What it shows (top to bottom):
 *   1. Header: venue · category · close date, the market title, the price in
 *      big type, the liquidity tier (A–D letter, DESCRIPTIVE only) and the
 *      next-day range ("Next-day range: 52–68%").
 *   2. A sentence about how past markets at about this price resolved
 *      (`historical_frequency`). This describes a GROUP of past markets, so it
 *      is printed as text and never drawn as a bar around this market's price.
 *   3. One row per source (this market first, then other venues, options,
 *      forecasters…): name + short note, a dot at its price on a shared
 *      0–100% axis, the price as text, and its liquidity tier. The bar behind
 *      the dot is the next-day range for this market (first row) and the range
 *      the source reported (bid–ask for other venues) for the rest.
 *   4. A highlighted "Consensus" row: an equal-weight log-odds pool of the
 *      sources (diamond marker, no bar).
 *   5. The 0–100% axis labels.
 *   6. Footer: disagreement badge (range of source prices), warnings, and a
 *      collapsible list of the liquidity details the tier was computed from.
 *
 * What it must NOT show (the product no longer claims these):
 *   - no "±" anywhere: ranges are printed as both ends ("52–68%") because
 *     they are often not centred on the price;
 *   - no claim that the letter says how far to trust a price.
 *
 * Data: one RELIABILITY object, the same shape the API's /v1/reliability
 * returns (see README.md "Data contracts" and public/data/examples.json).
 *
 * Robustness rules (all covered by OddsBars.test.jsx):
 *   - a single source is fine (no consensus row, disagreement says "single source");
 *   - a missing range draws only the dot and says "no range";
 *   - prices / ranges at or beyond 0 and 1 are clamped onto the axis;
 *   - long titles wrap instead of overflowing;
 *   - null grade / historical_frequency / move_interval_24h / consensus /
 *     disagreement / score / price, a source with no interval or grade, and
 *     an unparseable as_of all render as "n/a", "–" or nothing, never "NaN"
 *     and never a crash (the live API can send any of these).
 *
 * Drawing: every row's track is a tiny SVG that uses PERCENT coordinates
 * (x="62%"), so the axis stretches to any card width without a resize
 * observer and dots stay perfectly round. To change the axis ticks edit
 * AXIS_TICKS below; to change colours edit the CSS variables in styles.css.
 *
 * Also exported: <OddsBadge>, a one-line inline version
 * ("62% · next day 52–68% · Liquidity B").
 */
import { useId } from 'react';
import GradeBadge from './GradeBadge.jsx';
import DisagreementBadge from './DisagreementBadge.jsx';
import ExampleTag from './ExampleTag.jsx';
import { GRADE_LABEL, NO_TIER_TEXT, TIER_NAME, gradeColor, isGrade } from '../lib/grades.js';
import {
  clamp,
  dollarsFull,
  hoursText,
  int,
  isNum,
  pct,
  rangeText,
  safeInterval,
  shortDate,
  utcText,
  venueName,
} from '../lib/format.js';

/** Where vertical gridlines and axis labels go, as probabilities. */
export const AXIS_TICKS = [0, 0.25, 0.5, 0.75, 1];

/** Human names for the source `kind` field (shown in small caps under the name). */
const KIND_LABEL = {
  venue: 'exchange',
  options: 'options-implied',
  'options-implied': 'options-implied',
  forecast: 'forecasters',
  poll: 'polling model',
};

/**
 * @param {{ market: object, showExampleTag?: boolean }} props
 *   market: a RELIABILITY object.
 *   showExampleTag: force the "example data" tag (the Home page passes this
 *   when the whole file is marked `example: true`).
 */
export default function OddsBars({ market: rel, showExampleTag = false }) {
  const titleId = useId();
  if (!rel || typeof rel !== 'object') return null;

  const m = rel.market ?? {};
  // drop null / non-object entries so one bad source cannot break the card
  const sources = Array.isArray(rel.sources) ? rel.sources.filter((s) => s && typeof s === 'object') : [];
  const move24 = safeInterval(rel.move_interval_24h);

  // Show the consensus row only when it adds something: there is a consensus
  // price AND more than one source contributed to it.
  const showConsensus = sources.length > 1 && isNum(rel.consensus?.price);

  return (
    <article className="odds-card" aria-labelledby={titleId} data-testid="odds-bars">
      {/* ---------- 1. Header ---------- */}
      <header className="odds-head">
        <div className="odds-meta">
          <span>{venueName(m.venue)}</span>
          {m.category && <span>{m.category}</span>}
          {m.close_time && <span>closes {shortDate(m.close_time)}</span>}
          {(showExampleTag || rel.example) && <ExampleTag />}
        </div>
        <h3 className="odds-title" id={titleId}>
          {m.title ?? m.id ?? 'Untitled market'}
        </h3>
        <div className="odds-headline">
          <span className="odds-big" data-testid="headline">
            {pct(rel.price)}
          </span>
          <TierLabel grade={rel.grade} meaning={rel.grade_meaning} />
          <span className="odds-sub" data-testid="next-day">
            {move24 ? (
              <>
                Next-day range: <strong>{rangeText(move24)}</strong>
              </>
            ) : (
              'No next-day range (being retrained)'
            )}
          </span>
        </div>
      </header>

      {/* ---------- 2. How past markets at this price resolved ---------- */}
      <HistoricalFrequency hf={rel.historical_frequency} />

      {/* ---------- 3–5. Source rows, consensus, axis ---------- */}
      <div className="odds-rows" role="list" aria-label="Price by source">
        {sources.length === 0 && <p className="muted small">No sources reported for this market.</p>}
        {sources.map((s, i) => (
          // The first source is this market itself (the API always lists it
          // first). Its bar is the next-day range, NOT whatever `interval` the
          // source carries, so a historical band can never be drawn around it.
          <SourceRow key={`${s.name}-${i}`} source={s} primary={i === 0} move24={move24} />
        ))}
        {showConsensus && <ConsensusRow consensus={rel.consensus} />}
        <AxisRow />
      </div>
      {sources.length > 0 && (
        <p className="odds-legend muted small">
          Dots are prices. Bars: the range each source quotes (bid–ask on exchanges), and the next-day range for
          this market when one is available.
        </p>
      )}

      {/* ---------- 6. Footer ---------- */}
      <footer className="odds-foot">
        <DisagreementBadge disagreement={rel.disagreement} sourceCount={sources.length} />
        {Array.isArray(rel.warnings) && rel.warnings.length > 0 && (
          <ul className="odds-warnings" aria-label="Warnings">
            {rel.warnings.map((w, i) => (
              <li key={i}>
                {/* String(): a non-text warning must not crash React */}
                <WarnIcon /> {String(w)}
              </li>
            ))}
          </ul>
        )}
        {rel.features && typeof rel.features === 'object' && (
          <FeatureDetails features={rel.features} score={rel.score} asOf={rel.as_of} meaning={rel.grade_meaning} />
        )}
      </footer>
    </article>
  );
}

/* ------------------------------------------------------------------------ */
/* Header pieces                                                             */
/* ------------------------------------------------------------------------ */

/**
 * "Liquidity tier [B]", or "Liquidity tier: not enough trading data" when the
 * API sends grade: null. The badge tooltip carries the API's grade_meaning.
 */
function TierLabel({ grade, meaning }) {
  return (
    <span className="odds-tier" data-testid="tier">
      <span className="odds-tier-name">{TIER_NAME}</span>
      {isGrade(grade) ? (
        <GradeBadge grade={grade} size="lg" meaning={meaning} />
      ) : (
        <span className="odds-tier-none">{NO_TIER_TEXT}</span>
      )}
    </span>
  );
}

/**
 * The historical-frequency sentence:
 *   "Past markets at about this price resolved YES 71% of the time
 *    (90% CI 60–80%, 143 markets)."
 * plus the API's note ("Describes the group, not this market.").
 *
 * Important: this is a fact about OTHER markets, so it is text only. Do not
 * turn it into a bar on the track or a "±" next to the price.
 */
export function HistoricalFrequency({ hf }) {
  if (!hf || typeof hf !== 'object' || !isNum(hf.observed)) {
    return (
      <p className="odds-hist muted small" data-testid="historical-frequency">
        No comparison with past markets at this price is available.
      </p>
    );
  }
  const ci = safeInterval(hf.interval);
  const details = [ci ? `90% CI ${rangeText(ci)}` : null, isNum(hf.n) ? `${int(hf.n)} markets` : null].filter(Boolean);
  return (
    // The API's `note` repeats the sentence's first half, so it goes in the
    // tooltip; the visible text keeps only the caveat.
    <p
      className="odds-hist small"
      data-testid="historical-frequency"
      title={typeof hf.note === 'string' && hf.note ? hf.note : undefined}
    >
      Past markets at about this price resolved YES <strong>{pct(hf.observed)}</strong> of the time
      {details.length > 0 && ` (${details.join(', ')})`}.
      {hf.pooled === true && ' Pooled across liquidity tiers because few past markets matched this tier.'}
      <span className="muted"> Describes the group, not this market.</span>
    </p>
  );
}

/* ------------------------------------------------------------------------ */
/* Rows                                                                      */
/* ------------------------------------------------------------------------ */

/**
 * One source: label | track | price text | tier badge.
 * `primary` = this is the market itself; its bar is `move24` (next-day range).
 */
function SourceRow({ source: s, primary, move24 }) {
  const iv = primary ? move24 : safeInterval(s.interval);
  const kind = KIND_LABEL[s.kind] ?? s.kind;
  const name = s.name ?? 'Unnamed source';
  // Everything a screen reader (or hover tooltip) needs, in one sentence.
  const description = [
    `${name}${primary ? ' (this market)' : ''}: ${pct(s.price)}`,
    iv ? `${primary ? 'next-day range' : 'range'} ${rangeText(iv)}` : 'no range reported',
    isGrade(s.grade) ? `liquidity tier ${s.grade}` : null,
  ]
    .filter(Boolean)
    .join(', ');

  return (
    <div className="odds-row" role="listitem" data-testid="source-row">
      <div className="odds-label">
        <span className="odds-name">{name}</span>
        <span className="odds-note">
          {kind && <span className="odds-kind">{kind}</span>}
          {s.note && <span>{String(s.note)}</span>}
          {!iv && <span className="odds-nointerval">no range</span>}
        </span>
      </div>
      <Track price={s.price} interval={iv} color={gradeColor(s.grade)} description={description} />
      <span className="odds-value">{pct(s.price)}</span>
      <GradeBadge grade={s.grade} size="sm" nullTitle="No liquidity tier for this source" />
    </div>
  );
}

/**
 * The highlighted consensus row; a diamond marker and no bar.
 * consensus = { price, method: "equal-weight log-odds pool", n_sources }.
 */
function ConsensusRow({ consensus }) {
  const method = typeof consensus.method === 'string' && consensus.method ? consensus.method : 'pool of the sources';
  const note = isNum(consensus.n_sources) ? `${method} of ${consensus.n_sources} sources` : method;
  const description = `Consensus: ${pct(consensus.price)}, ${note}`;
  return (
    <div className="odds-row odds-consensus" role="listitem" data-testid="consensus-row">
      <div className="odds-label">
        <span className="odds-name">Consensus</span>
        <span className="odds-note">{note}</span>
      </div>
      <Track price={consensus.price} interval={null} color="var(--ink-consensus)" description={description} diamond />
      <span className="odds-value">{pct(consensus.price)}</span>
      {/* empty cell keeps the grid columns aligned with the rows above */}
      <span aria-hidden="true" />
    </div>
  );
}

/** Tick labels (0% 25% 50% 75% 100%) under the track column. */
function AxisRow() {
  return (
    <div className="odds-row odds-axis" aria-hidden="true">
      {/* empty label cell (class odds-label so it follows the same phone layout) */}
      <span className="odds-label" />
      <svg className="odds-track odds-axis-svg" height="14">
        {AXIS_TICKS.map((t) => (
          <text
            key={t}
            x={`${t * 100}%`}
            y="11"
            // keep the end labels inside the card: left-align 0%, right-align 100%
            textAnchor={t === 0 ? 'start' : t === 1 ? 'end' : 'middle'}
          >
            {Math.round(t * 100)}%
          </text>
        ))}
      </svg>
      <span />
      <span />
    </div>
  );
}

/* ------------------------------------------------------------------------ */
/* The track: gridlines + range bar + price marker                           */
/* ------------------------------------------------------------------------ */

const TRACK_H = 24; // px height of each row's SVG
const BAR_H = 8; // px thickness of the range bar
const MID = TRACK_H / 2;

/**
 * @param {{ price: number, interval: [number,number] | null, color: string,
 *           description: string, diamond?: boolean }} props
 * `interval` must already be cleaned by safeInterval() (clamped to [0, 1]).
 */
function Track({ price, interval, color, description, diamond = false }) {
  const p = clamp(price); // null if the price is missing
  const x = (v) => `${v * 100}%`;
  return (
    <svg className="odds-track" height={TRACK_H} role="img" aria-label={description}>
      <title>{description}</title>
      {/* faint gridlines; the 50% line is a touch stronger as a visual anchor */}
      {AXIS_TICKS.map((t) => (
        <line key={t} x1={x(t)} x2={x(t)} y1="2" y2={TRACK_H - 2} className={t === 0.5 ? 'grid-mid' : 'grid'} />
      ))}
      {/* range bar (omitted when there is none) */}
      {interval && (
        <rect
          data-testid="interval-bar"
          data-lo={interval[0]}
          data-hi={interval[1]}
          x={x(interval[0])}
          // a minimum visible width so a razor-thin range still shows up
          width={`${Math.max((interval[1] - interval[0]) * 100, 0.6)}%`}
          y={MID - BAR_H / 2}
          height={BAR_H}
          rx={BAR_H / 2}
          fill={color}
          className="interval-bar"
        />
      )}
      {/* price marker. A nested <svg> positioned at x="p%" lets us draw the
          marker in pixel units around (0, 0), so it stays round at any width. */}
      {p !== null && (
        <svg x={x(p)} y={MID} overflow="visible" data-testid="price-marker" data-p={p}>
          {diamond ? (
            <polygon points="0,-7 7,0 0,7 -7,0" fill={color} className="marker" />
          ) : (
            <circle r="6" fill={color} className="marker" />
          )}
        </svg>
      )}
    </svg>
  );
}

/* ------------------------------------------------------------------------ */
/* Footer pieces                                                             */
/* ------------------------------------------------------------------------ */

function WarnIcon() {
  // small triangle icon so the warning is not signalled by colour alone
  return (
    <svg className="warn-icon" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
      <path d="M6 1 L11 10.5 H1 Z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
      <rect x="5.35" y="4.2" width="1.3" height="3.4" fill="currentColor" />
      <rect x="5.35" y="8.2" width="1.3" height="1.3" fill="currentColor" />
    </svg>
  );
}

/**
 * Liquidity details behind a <details> toggle. Each entry: [key, label, formatter].
 * The keys are EXACTLY the API's `features` keys. dollar_volume and n_trades
 * cover the past 7 days. Null values (e.g. wallet concentration on Kalshi,
 * which has no public wallets) are shown as "not available".
 * Add/rename features here.
 */
export const FEATURES = [
  ['dollar_volume', 'Dollar volume, 7 days', dollarsFull],
  ['n_trades', 'Trades, 7 days', int],
  ['hours_since_last_trade', 'Time since last trade', hoursText],
  ['amihud', 'Price impact per $ (Amihud)', (v) => v.toExponential(1)],
  ['roll_spread', 'Implied spread (Roll)', (v) => `${(v * 100).toFixed(1)} pts`],
  ['quoted_spread', 'Quoted spread', (v) => `${(v * 100).toFixed(1)} pts`],
  ['top5_wallet_share', 'Top-5 wallet share of volume', (v) => pct(v)],
  ['washlike_share', 'Round-trip (wash-like) share', (v) => pct(v)],
  ['thin_hours_share', 'Volume in thin hours', (v) => pct(v)],
];

function FeatureDetails({ features, score, asOf, meaning }) {
  const asOfStr = utcText(asOf);
  return (
    <details className="odds-details">
      <summary>Liquidity details</summary>
      {typeof meaning === 'string' && meaning && <p className="small">{meaning}</p>}
      <dl>
        {FEATURES.map(([key, label, fmt]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd data-testid={`feature-${key}`}>
              {isNum(features[key]) ? fmt(features[key]) : <span className="muted">not available</span>}
            </dd>
          </div>
        ))}
        {isNum(score) && (
          <div>
            <dt>Liquidity score</dt>
            <dd>{score.toFixed(2)}</dd>
          </div>
        )}
      </dl>
      {asOfStr && <p className="muted small">As of {asOfStr}</p>}
    </details>
  );
}

/* ------------------------------------------------------------------------ */
/* OddsBadge: inline version for running text                                */
/* ------------------------------------------------------------------------ */

/**
 * <OddsBadge market={rel} /> renders "62% · next day 52–68% · Liquidity B" inline.
 * You can also pass the numbers directly:
 *   <OddsBadge price={0.62} nextDay={[0.52, 0.68]} grade="B" />
 * Parts with no data (no next-day range, null tier) are simply left out.
 */
export function OddsBadge({ market, price, nextDay, grade }) {
  const p = market?.price ?? price;
  const range = safeInterval(market?.move_interval_24h ?? nextDay);
  const g = market?.grade ?? grade;
  // Spoken version: "62%, next-day range 52 to 68%, liquidity tier B"
  const label = [
    pct(p),
    range ? `next-day range ${rangeText(range).replace('–', ' to ')}` : null,
    isGrade(g) ? `liquidity tier ${g}` : null,
  ]
    .filter(Boolean)
    .join(', ');
  return (
    <span className="odds-badge" aria-label={label} title={label} data-testid="odds-badge">
      <span aria-hidden="true">
        {pct(p)}
        {range && ` · next day ${rangeText(range)}`}
        {isGrade(g) && (
          <>
            {' · Liquidity '}
            <span className={`odds-badge-grade grade-${g}`} title={`${TIER_NAME} ${GRADE_LABEL[g]}`}>
              {g}
            </span>
          </>
        )}
      </span>
    </span>
  );
}
