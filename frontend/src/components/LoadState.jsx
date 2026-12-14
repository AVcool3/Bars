/**
 * LoadState: the shared "loading / not yet computed / missing" panels.
 *
 * Pages call useJson() (src/lib/data.js) and, unless the state is 'ok',
 * render <LoadState result={...} what="..." /> instead of their content.
 *  - loading : a quiet one-liner while the fetch is in flight
 *  - pending : the file exists but the backend has not finished computing
 *  - missing : file not found / unreadable (the error text is shown small,
 *              which helps when wiring up real data)
 */
export default function LoadState({ result, what, file }) {
  if (result.state === 'loading') {
    return (
      <p className="muted" role="status">
        Loading {what}…
      </p>
    );
  }
  const pending = result.state === 'pending';
  return (
    <div className="notice" role="status" data-testid="not-computed">
      <h2 className="notice-title">{capital(what)}: results not yet computed</h2>
      <p>
        {pending
          ? 'The analysis is still running. This page will fill in automatically once the backend writes its final results.'
          : `No results file was found yet. When the backend writes ${file ?? 'the results file'}, this page will show it.`}
      </p>
      {result.error && <p className="notice-detail">{result.error}</p>}
    </div>
  );
}

function capital(s = '') {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
