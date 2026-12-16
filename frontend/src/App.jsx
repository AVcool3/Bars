/**
 * App shell: site header, tab navigation, and the current page.
 *
 * Routing is a plain URL hash (#/verify, #/evidence, #/cross-venue, #/attacks, #/method), so the
 * site works from any static file server with no router library and no
 * server-side rewrites. To add a page: add an entry to PAGES below.
 */
import { useEffect, useState } from 'react';
import Home from './pages/Home.jsx';
import Verify from './pages/Verify.jsx';
import Evidence from './pages/Evidence.jsx';
import CrossVenue from './pages/CrossVenue.jsx';
import AttackLab from './pages/AttackLab.jsx';
import Method from './pages/Method.jsx';

/** Tabs, in display order. `path` is what follows "#/" in the URL. */
export const PAGES = [
  { path: '', label: 'Home', Component: Home },
  // Verify: check a sentence about a market before publishing it (POST /v1/verify)
  { path: 'verify', label: 'Verify', Component: Verify },
  { path: 'evidence', label: 'Evidence', Component: Evidence },
  { path: 'cross-venue', label: 'Cross-venue', Component: CrossVenue },
  { path: 'attacks', label: 'Attack lab', Component: AttackLab },
  { path: 'method', label: 'Method', Component: Method },
];

/** "#/evidence" -> "evidence"; unknown paths fall back to the home page. */
export function routeFromHash(hash) {
  const path = String(hash || '').replace(/^#\/?/, '').split(/[?#]/)[0];
  return PAGES.some((p) => p.path === path) ? path : '';
}

export default function App() {
  const [route, setRoute] = useState(() => routeFromHash(window.location.hash));

  // Re-render when the hash changes (tab clicks, back/forward buttons).
  useEffect(() => {
    const onHash = () => {
      setRoute(routeFromHash(window.location.hash));
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const page = PAGES.find((p) => p.path === route) ?? PAGES[0];
  const { Component } = page;

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="site-header">
        <div className="site-header-inner">
          <a className="brand" href="#/">
            <BrandMark /> Error Bars
          </a>
          <nav aria-label="Pages">
            <ul className="tabs">
              {PAGES.map((p) => (
                <li key={p.path}>
                  <a href={`#/${p.path}`} aria-current={p.path === route ? 'page' : undefined}>
                    {p.label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </div>
      </header>
      <main id="main" className="container">
        <Component />
      </main>
      <footer className="site-footer container">
        Error Bars checks prediction-market numbers: price, freshness, contract terms and other venues. Descriptive statistics, not financial advice.
      </footer>
    </>
  );
}

/** Small logo: an error bar with a dot. */
function BrandMark() {
  return (
    <svg width="22" height="14" viewBox="0 0 22 14" aria-hidden="true">
      <rect x="1" y="5" width="20" height="4" rx="2" className="brand-bar" />
      <circle cx="12" cy="7" r="4.5" className="brand-dot" />
    </svg>
  );
}
