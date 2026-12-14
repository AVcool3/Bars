/**
 * ExampleTag: a small "example data" pill.
 *
 * Shown whenever a data file says `"example": true` or `"status": "example"`
 * so nobody mistakes the made-up fixture numbers for real results.
 * When the backend writes real files (status "final", no example flag) the
 * tag disappears automatically.
 */
export default function ExampleTag({ children = 'example data' }) {
  return (
    <span className="example-tag" title="Made-up numbers for layout only. Not real market data or results.">
      {children}
    </span>
  );
}

/** True when a loaded data file should be labelled as example data. */
export function isExampleData(data) {
  return Boolean(data && (data.example === true || data.status === 'example'));
}
