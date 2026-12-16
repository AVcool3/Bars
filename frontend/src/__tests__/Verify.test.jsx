// Tests for the Verify page and its API helper (src/lib/verify.js).
// fetch is mocked everywhere; nothing here talks to a real server.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import Verify from '../pages/Verify.jsx';
import { PAGES, routeFromHash } from '../App.jsx';
import { buildVerifyRequest, parsePercent, postVerify, verifyUrl } from '../lib/verify.js';

const fixture = JSON.parse(fs.readFileSync(path.resolve(__dirname, './fixtures/verify_examples.json'), 'utf8'));
const okExample = fixture.examples.find((x) => x.response.verdict === 'ok');

/** A minimal fake fetch Response. */
const res = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => body });

/**
 * Fake fetch that serves the examples file for GETs of verify_examples.json
 * and hands POSTs to `onPost(url, init)`.
 */
function fakeFetch(onPost) {
  return vi.fn(async (url, init) => {
    if (String(url).endsWith('verify_examples.json')) return res(200, fixture);
    if (init?.method === 'POST') return onPost(url, init);
    return res(404, null);
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('verify helpers', () => {
  it('parsePercent reads percentages', () => {
    expect(parsePercent('64')).toBe(0.64);
    expect(parsePercent(' 64.5% ')).toBe(0.645);
    expect(parsePercent('')).toBeNull();
    expect(parsePercent('abc')).toBeNull();
    expect(parsePercent('140')).toBeNull();
  });

  it('buildVerifyRequest trims and drops empty optional fields', () => {
    expect(buildVerifyRequest({ claim: '  ', venue: 'kalshi', marketId: ' KX-1 ', statedPercent: '', statedAsOf: '' })).toEqual({
      venue: 'kalshi',
      market_id: 'KX-1',
    });
    expect(
      buildVerifyRequest({ claim: 'Markets imply 64%', venue: 'kalshi', marketId: 'KX-1', statedPercent: '64', statedAsOf: '2026-12-16T15:00:00Z' }),
    ).toEqual({ claim: 'Markets imply 64%', venue: 'kalshi', market_id: 'KX-1', stated_probability: 0.64, stated_as_of: '2026-12-16T15:00:00Z' });
  });

  it('postVerify POSTs JSON and returns the result', async () => {
    const f = vi.fn(async () => res(200, okExample.response));
    const r = await postVerify({ venue: 'kalshi', market_id: 'KX-1' }, { base: 'http://api', fetchImpl: f });
    expect(r).toEqual({ state: 'ok', data: okExample.response });
    expect(f.mock.calls[0][0]).toBe(verifyUrl('http://api'));
    expect(f.mock.calls[0][1].method).toBe('POST');
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ venue: 'kalshi', market_id: 'KX-1' });
  });

  it('postVerify never throws and reports FastAPI validation errors', async () => {
    const r = await postVerify(
      { venue: 'kalshi', market_id: 'KX-1' },
      { base: 'http://api', fetchImpl: async () => res(422, { detail: [{ loc: ['body', 'market_id'], msg: 'field required' }] }) },
    );
    expect(r).toEqual({ state: 'missing', error: 'API returned HTTP 422: market_id: field required' });
    const r2 = await postVerify(
      { venue: 'kalshi', market_id: 'KX-1' },
      {
        base: 'http://api',
        fetchImpl: async () => {
          throw new TypeError('Failed to fetch');
        },
      },
    );
    expect(r2.state).toBe('missing');
  });
});

describe('<Verify> page', () => {
  it('is in the nav at #/verify', () => {
    expect(PAGES.some((p) => p.path === 'verify' && p.label === 'Verify')).toBe(true);
    expect(routeFromHash('#/verify')).toBe('verify');
  });

  it('shows the examples, tagged as example data, before anything is checked', async () => {
    vi.stubEnv('VITE_API_URL', '');
    vi.stubGlobal('fetch', fakeFetch(() => res(500, null)));
    render(<Verify />);
    const examples = await screen.findByTestId('verify-examples');
    await waitFor(() => expect(within(examples).getAllByTestId('claim-check')).toHaveLength(3));
    expect(within(examples).getAllByText('example data').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByTestId('verify-not-configured')).toBeInTheDocument();
  });

  it('falls back to the examples when the POST fails', async () => {
    vi.stubEnv('VITE_API_URL', 'http://api');
    const f = fakeFetch(async () => {
      throw new TypeError('Failed to fetch');
    });
    vi.stubGlobal('fetch', f);
    render(<Verify />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Check' }));
    expect(await screen.findByTestId('verify-error')).toHaveTextContent(/Could not reach the API at http:\/\/api/);
    expect(screen.getByTestId('verify-error')).toHaveTextContent(/Showing example checks instead/);
    const examples = screen.getByTestId('verify-examples');
    await waitFor(() => expect(within(examples).getAllByTestId('claim-check')).toHaveLength(3));
    expect(within(examples).getAllByText('example data').length).toBeGreaterThanOrEqual(1);
    // the POST carried the prefilled form
    const post = f.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(post[0]).toBe('http://api/v1/verify');
    expect(JSON.parse(post[1].body)).toMatchObject({ venue: 'kalshi', market_id: 'KXFEDDECISION-27MAR-C25', stated_probability: 0.64 });
  });

  it('renders the live result (and hides the examples) when the POST succeeds', async () => {
    vi.stubEnv('VITE_API_URL', 'http://api');
    vi.stubGlobal('fetch', fakeFetch(async () => res(200, okExample.response)));
    render(<Verify />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Check' }));
    const card = await screen.findByTestId('claim-check');
    expect(card).toHaveAttribute('data-verdict', 'ok');
    expect(screen.queryByTestId('verify-examples')).not.toBeInTheDocument();
    expect(screen.queryByText('example data')).not.toBeInTheDocument();
  });

  it('blocks a bad stated probability', async () => {
    vi.stubEnv('VITE_API_URL', '');
    vi.stubGlobal('fetch', fakeFetch(() => res(500, null)));
    render(<Verify />);
    const user = userEvent.setup();
    const pct = screen.getByLabelText(/Stated probability/);
    await user.clear(pct);
    await user.type(pct, '164');
    expect(screen.getByRole('button', { name: 'Check' })).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent(/between 0 and 100/);
  });
});
