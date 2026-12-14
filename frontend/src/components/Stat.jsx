/**
 * Stat: one headline number in a small card ("big number + small label").
 *
 * Used in a row of cards (wrap them in <div className="stat-row">) on the
 * Attack lab and Cross-venue pages. `note` is an optional extra line in
 * smaller grey text under the label, for a short "what this means".
 * Styles: `.stat`, `.stat-value`, `.stat-label`, `.stat-note` in styles.css.
 */
export default function Stat({ label, value, note }) {
  return (
    <div className="stat">
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
      {note && <div className="stat-note">{note}</div>}
    </div>
  );
}
