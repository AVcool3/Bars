/**
 * OddsBars: the "forest plot" card for one market. This is the core component.
 *
 * What it shows (top to bottom):
 *   1. Header: venue · category · close date, the market title, the headline
 *      "62% ± 9" and the overall grade badge.
 *   2. One row per source (Kalshi, Polymarket, options, forecasters…): the
 *      source name + a short note, a dot at its price and a bar for its 90%
 *      interval on a shared 0–100% axis, the price as text, and its grade.
 *   3. A highlighted "Consensus" row (weighted logit average of the sources).
 *   4. The 0–100% axis labels.
 *   5. Footer: disagreement badge, warnings, and a collapsible list of the
 *      liquidity features the grade was computed from.
 *
 * Data: one RELIABILITY object, the same shape the API's /v1/reliability
 * returns (see README.md "Data contracts" and public/data/examples.json).
 *
 * Robustness rules (all covered by OddsBars.test.jsx):
 *   - a single source is fine (no consensus row needed, disagreement says "single source");
 *   - a missing interval draws only the dot and says "no interval";
 *   - prices / intervals at or beyond 0 and 1 are clamped onto the axis;
 *   - long titles wrap instead of overflowing;
 *   - null grade / interval_90 / consensus / disagreement / score / price, a
 *     source with no interval or grade, and an unparseable as_of all render
 *     as "n/a", "–" or nothing, never "NaN" and never a crash (the live API
 *     can send any of these).
 *
 * Drawing: every row's track is a tiny SVG that uses PERCENT coordinates
 * (x="62%"), so the axis stretches to any card width without a resize
 * observer and dots stay perfectly round. To change the axis ticks edit
 * AXIS_TICKS below; to change colours edit the CSS variables in styles.css.
 *
 * Also exported: <OddsBadge>, a one-line inline version ("62% ±9 · B").
 */
import { useId } from 'react';
import GradeBadge from './GradeBadge.jsx';
import DisagreementBadge from './DisagreementBadge.jsx';
import ExampleTag from './ExampleTag.jsx';
import { gradeColor, isGrade } from '../lib/grades.js';
import {
  clamp,
  dollars,
  int,
  isNum,
  pct,
  plusMinusText,
  rangeText,
  safeInterval,
  shortDate,
  venueName,
} from '../lib/format.js';

/** Where vertical gridlines and axis labels go, as probabilities. */
export const AXIS_TICKS = [0, 0.25, 0.5, 0.75, 1];

/** Human names for the source `kind` field (shown in small caps under the name). */
const KIND_LABEL = {
  venue: 'exchange',
  options: 'options-implied',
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
  const headlineIv = safeInterval(rel.interval_90);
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
            {headlineIv && <span className="odds-pm"> {plusMinusText(rel.interval_90)}</span>}
          </span>
          <GradeBadge grade={rel.grade} size="lg" />
          <span className="odds-sub">
            {headlineIv ? (
              <>
                90% band <strong>{rangeText(headlineIv)}</strong>
              </>
            ) : (
              'no calibration band'
            )}
            {move24 && (
              <>
                {' · '}
                in 24 h likely <strong>{rangeText(move24)}</strong>
              </>
            )}
          </span>
        </div>
      </header>

      {/* ---------- 2–4. Source rows, consensus, axis ---------- */}
      <div className="odds-rows" role="list" aria-label="Price and 90% interval by source">
        {sources.length === 0 && <p className="muted small">No sources reported for this market.</p>}
        {sources.map((s, i) => (
          <SourceRow key={`${s.name}-${i}`} source={s} />
        ))}
        {showConsensus && <ConsensusRow consensus={rel.consensus} />}
        <AxisRow />
      </div>

      {/* ---------- 5. Footer ---------- */}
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
        {rel.features && <FeatureDetails features={rel.features} score={rel.score} asOf={rel.as_of} />}
      </footer>
    </article>
  );
}

/* ------------------------------------------------------------------------ */
/* Rows                                                                      */
/* ------------------------------------------------------------------------ */

/** One source: label | track | price text | grade badge. */
function SourceRow({ source: s }) {
  const iv = safeInterval(s.interval);
  const kind = KIND_LABEL[s.kind] ?? s.kind;
  const name = s.name ?? 'Unnamed source';
  // Everything a screen reader (or hover tooltip) needs, in one sentence.
  const description = [
    `${name}: ${pct(s.price)}`,
    iv ? `90% interval ${rangeText(iv)}` : 'no interval reported',
    isGrade(s.grade) ? `grade ${s.grade}` : 'not graded',
    isNum(s.weight) ? `weight in consensus ${Math.round(s.weight * 100)}%` : null,
  ]
    .filter(Boolean)
    .join(', ');

  return (
    <div className="odds-row" role="listitem" data-testid="source-row">
      <div className="odds-label">
        <span className="odds-name">{name}</span>
        <span className="odds-note">
          {kind && <span className="odds-kind">{kind}</span>}
          {s.note && <span>{s.note}</span>}
          {!iv && <span className="odds-nointerval">no interval</span>}
        </span>
      </div>
      <Track price={s.price} interval={iv} color={gradeColor(s.grade)} description={description} />
      <span className="odds-value">{pct(s.price)}</span>
      <GradeBadge grade={s.grade} size="sm" />
    </div>
  );
}

/** The highlighted consensus row; uses a diamond marker instead of a dot. */
function ConsensusRow({ consensus }) {
  const iv = safeInterval(consensus.interval);
  const description = `Consensus: ${pct(consensus.price)}${iv ? `, 90% interval ${rangeText(iv)}` : ''}`;
  return (
    <div className="odds-row odds-consensus" role="listitem" data-testid="consensus-row">
      <div className="odds-label">
        <span className="odds-name">Consensus</span>
        <span className="odds-note">weighted average of sources</span>
      </div>
      <Track price={consensus.price} interval={iv} color="var(--ink-consensus)" description={description} diamond />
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
/* The track: gridlines + interval bar + price marker                        */
/* ------------------------------------------------------------------------ */

const TRACK_H = 24; // px height of each row's SVG
const BAR_H = 8; // px thickness of the interval bar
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
      {/* 90% interval bar (omitted when the source gave none) */}
      {interval && (
        <rect
          data-testid="interval-bar"
          data-lo={interval[0]}
          data-hi={interval[1]}
          x={x(interval[0])}
          // a minimum visible width so a razor-thin interval still shows up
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
 * Feature list behind a <details> toggle. Each entry: [key, label, formatter].
 * Null values (e.g. wallet concentration on Kalshi, which has no public wallets)
 * are shown as "not available". Add/rename features here.
 */
const FEATURES = [
  ['dollar_volume_7d', 'Dollar volume, 7 days', dollars],
  ['trades_7d', 'Trades, 7 days', int],
  ['hours_since_last_trade', 'Hours since last trade', (v) => (v < 1 ? `${Math.round(v * 60)} min` : `${v.toFixed(1)} h`)],
  ['amihud', 'Price impact per $ (Amihud)', (v) => v.toExponential(1)],
  ['roll_spread', 'Implied spread (Roll)', (v) => `${(v * 100).toFixed(1)} pts`],
  ['quoted_spread', 'Quoted spread', (v) => `${(v * 100).toFixed(1)} pts`],
  ['top5_wallet_share', 'Top-5 wallet share of volume', (v) => pct(v)],
  ['washlike_share', 'Round-trip (wash-like) share', (v) => pct(v)],
  ['thin_hours_share', 'Volume in thin hours', (v) => pct(v)],
];

function FeatureDetails({ features, score, asOf }) {
  return (
    <details className="odds-details">
      <summary>What the grade is based on</summary>
      <dl>
        {FEATURES.map(([key, label, fmt]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>{isNum(features[key]) ? fmt(features[key]) : <span className="muted">not available</span>}</dd>
          </div>
        ))}
        {isNum(score) && (
          <div>
            <dt>Liquidity score</dt>
            <dd>{score.toFixed(2)}</dd>
          </div>
        )}
      </dl>
      {asOfText(asOf) && <p className="muted small">As of {asOfText(asOf)} UTC</p>}
    </details>
  );
}

/**
 * "2026-12-14T09:00:00Z" -> "2026-12-14 09:00", or '' when missing/unparseable.
 * (A bad date would otherwise make toISOString() throw and blank the page.)
 */
function asOfText(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toISOString().slice(0, 16).replace('T', ' ');
}

/* ------------------------------------------------------------------------ */
/* OddsBadge: inline version for running text                                */
/* ------------------------------------------------------------------------ */

/**
 * <OddsBadge market={rel} /> renders "62% ±9 · B" inline.
 * You can also pass the numbers directly: <OddsBadge price={0.62} interval={[0.53, 0.7]} grade="B" />.
 */
export function OddsBadge({ market, price, interval, grade }) {
  const p = market?.price ?? price;
  const iv = market?.interval_90 ?? interval;
  const g = market?.grade ?? grade;
  const pm = plusMinusText(iv, { space: false });
  const label = `${pct(p)}${pm ? `, plus or minus ${pm.slice(1)} points` : ''}${isGrade(g) ? `, grade ${g}` : ''}`;
  return (
    <span className="odds-badge" aria-label={label} title={label} data-testid="odds-badge">
      <span aria-hidden="true">
        {pct(p)}
        {pm && ` ${pm}`}
        {isGrade(g) && (
          <>
            {' · '}
            <span className={`odds-badge-grade grade-${g}`}>{g}</span>
          </>
        )}
      </span>
    </span>
  );
}
