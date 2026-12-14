/**
 * Attack lab: results of SIMULATED manipulation attacks (pumps, wash trades,
 * spoofing…) against synthetic order books, and whether the grade noticed.
 *
 * Data: public/data/attacks.json
 *   { status, attacks: [{ attack, depth_usd, budget_usd, price_move, cost_usd,
 *                          grade_before, grade_after, detected }], notes: [...] }
 * Same missing / "pending" handling as the Evidence page.
 *
 * Layout: headline counts, the cost-vs-depth chart, then the full table.
 * `AttackLab` loads the file; `AttackView` only renders (used by tests).
 */
import LoadState from '../components/LoadState.jsx';
import ExampleTag, { isExampleData } from '../components/ExampleTag.jsx';
import GradeBadge from '../components/GradeBadge.jsx';
import CostDepthChart, { costPerPoint } from '../components/charts/CostDepthChart.jsx';
import { FILES, useJson } from '../lib/data.js';
import { dollars, isNum } from '../lib/format.js';

export default function AttackLab() {
  const result = useJson(FILES.attacks);
  return (
    <section aria-labelledby="attack-title" data-ready={result.state !== 'loading' ? 'true' : undefined}>
      <h1 id="attack-title" className="page-title">
        Attack lab: can the grade spot manipulation?
      </h1>
      {result.state === 'ok' ? (
        <AttackView data={result.data} />
      ) : (
        <LoadState result={result} what="Attack simulations" file="public/data/attacks.json" />
      )}
    </section>
  );
}

export function AttackView({ data }) {
  if (!data || data.status === 'pending') return <LoadState result={{ state: 'pending' }} what="Attack simulations" />;
  const attacks = Array.isArray(data.attacks) ? data.attacks : [];
  const caught = attacks.filter((a) => a.detected).length;

  return (
    <div className="attacks">
      <p className="lede">
        We simulate an attacker with a fixed budget trying to move a market’s price, on order books of different
        depths, then recompute the grade. A good grade should drop (or flag the market) when someone is pushing it
        around. {isExampleData(data) && <ExampleTag>example data, not real results</ExampleTag>}
      </p>

      <div className="stat-row">
        <Stat label="Simulated attacks" value={attacks.length} />
        <Stat label="Caught by the grade" value={caught} />
        <Stat label="Missed" value={attacks.length - caught} />
      </div>

      <section className="ev-section">
        <h2>Cost to move the price vs. market depth</h2>
        <p className="muted section-intro">
          Each mark is one simulated attack. Deeper markets cost more to move. The worrying marks are crosses at the
          bottom: cheap attacks the grade did not notice.
        </p>
        <CostDepthChart attacks={attacks} />
      </section>

      <section className="ev-section">
        <h2>All attacks</h2>
        <div className="table-wrap">
          <table data-testid="attack-table">
            <thead>
              <tr>
                <th scope="col">Attack</th>
                <th scope="col" className="num">Depth</th>
                <th scope="col" className="num">Budget</th>
                <th scope="col" className="num">Spent</th>
                <th scope="col" className="num">Price move</th>
                <th scope="col" className="num">Cost / point</th>
                <th scope="col">Grade before → after</th>
                <th scope="col">Caught?</th>
              </tr>
            </thead>
            <tbody>
              {attacks.map((a, i) => (
                <tr key={i}>
                  <td>{a.attack}</td>
                  <td className="num">{dollars(a.depth_usd)}</td>
                  <td className="num">{dollars(a.budget_usd)}</td>
                  <td className="num">{dollars(a.cost_usd)}</td>
                  <td className="num">{isNum(a.price_move) ? ptsText(a.price_move) : '–'}</td>
                  <td className="num">{dollars(costPerPoint(a))}</td>
                  <td>
                    <span className="grade-change">
                      <GradeBadge grade={a.grade_before} size="sm" />
                      <span aria-label="became">→</span>
                      <GradeBadge grade={a.grade_after} size="sm" />
                    </span>
                  </td>
                  <td>
                    <span className={`verdict verdict-${a.detected ? 'pass' : 'fail'}`}>
                      <span aria-hidden="true">{a.detected ? '✓' : '✗'}</span> {a.detected ? 'Caught' : 'Missed'}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {Array.isArray(data.notes) && data.notes.length > 0 && (
        <ul className="notes">
          {data.notes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** 0.12 -> "12 pts", 0.01 -> "1 pt". */
function ptsText(move) {
  const n = Math.round(move * 100);
  return `${n} ${Math.abs(n) === 1 ? 'pt' : 'pts'}`;
}

/** Big number + small label. */
function Stat({ label, value }) {
  return (
    <div className="stat">
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}
