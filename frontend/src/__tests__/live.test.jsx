// Tests for the live API hook (src/lib/live.js) and the Live box on the Home page.
// fetch is mocked everywhere; nothing here talks to a real server.
import { act, render, renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { NOT_CONFIGURED, REFRESH_MS, apiBase, loadReliability, reliabilityUrl, useReliability } from '../lib/live.js';
import LiveBox from '../components/LiveBox.jsx';

// One RELIABILITY object from the example fixture (src/__tests__/fixtures/): the API returns this shape.
const examples = JSON.parse(fs.readFileSync(path.resolve(__dirname, './fixtures/examples.json'), 'utf8'));
const market = examples.markets[0];

/** A minimal fake fetch Response. */
const res = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => body });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.useRealTimers();
});

describe('apiBase / reliabilityUrl', () => {
  it('strips trailing slashes from VITE_API_URL', () => {
    vi.stubEnv('VITE_API_URL', 'http://localhost:8000///');
    expect(apiBase()).toBe('http://localhost:8000');
  });

  it('is empty when VITE_API_URL is unset', () => {
    vi.stubEnv('VITE_API_URL', '');
    expect(apiBase()).toBe('');
  });

  it('URL-encodes the market id', () => {
    expect(reliabilityUrl('http://h', 'polymarket', 'a b&c')).toBe('http://h/v1/reliability?venue=polymarket&id=a%20b%26c');
  });
});

describe('loadReliability', () => {
  it('returns ok with the RELIABILITY object', async () => {
    const f = vi.fn(async () => res(200, market));
    const r = await loadReliability('kalshi', 'KX-1', { base: 'http://api', fetchImpl: f });
    expect(r.state).toBe('ok');
    expect(r.data).toEqual(market);
    expect(f).toHaveBeenCalledWith('http://api/v1/reliability?venue=kalshi&id=KX-1', expect.any(Object));
  });

  it('returns missing with FastAPI\'s detail on an HTTP error', async () => {
    const r = await loadReliability('kalshi', 'KX-1', {
      base: 'http://api',
      fetchImpl: async () => res(502, { detail: 'could not reach kalshi: HTTPError' }),
    });
    expect(r).toEqual({ state: 'missing', error: 'API returned HTTP 502: could not reach kalshi: HTTPError' });
  });

  it('returns missing on a network error (never throws)', async () => {
    const r = await loadReliability('kalshi', 'KX-1', {
      base: 'http://api',
      fetchImpl: async () => {
        throw new TypeError('Failed to fetch');
      },
    });
    expect(r.state).toBe('missing');
    expect(r.error).toMatch(/Could not reach the API/);
  });

  it('does not fetch when the base URL is empty', async () => {
    const f = vi.fn();
    const r = await loadReliability('kalshi', 'KX-1', { base: '', fetchImpl: f });
    expect(r).toEqual({ state: 'missing', error: NOT_CONFIGURED });
    expect(f).not.toHaveBeenCalled();
  });
});

describe('useReliability', () => {
  it('goes loading -> ok and calls the env URL without a double slash', async () => {
    vi.stubEnv('VITE_API_URL', 'http://localhost:8000/');
    const f = vi.fn(async () => res(200, market));
    vi.stubGlobal('fetch', f);
    const { result } = renderHook(() => useReliability('kalshi', 'KXFED'));
    expect(result.current.state).toBe('loading');
    await waitFor(() => expect(result.current.state).toBe('ok'));
    expect(result.current.data.market.title).toBe(market.market.title);
    expect(f.mock.calls[0][0]).toBe('http://localhost:8000/v1/reliability?venue=kalshi&id=KXFED');
  });

  it('returns missing on an HTTP error', async () => {
    vi.stubEnv('VITE_API_URL', 'http://localhost:8000');
    vi.stubGlobal('fetch', vi.fn(async () => res(404, { detail: 'market not found' })));
    const { result } = renderHook(() => useReliability('kalshi', 'NOPE'));
    await waitFor(() => expect(result.current.state).toBe('missing'));
    expect(result.current.error).toMatch(/404/);
    expect(result.current.error).toMatch(/market not found/);
  });

  it('returns {state:"missing", error:"VITE_API_URL not set"} and does not fetch when unset', async () => {
    vi.stubEnv('VITE_API_URL', '');
    const f = vi.fn();
    vi.stubGlobal('fetch', f);
    const { result } = renderHook(() => useReliability('kalshi', 'KXFED'));
    await waitFor(() => expect(result.current).toEqual({ state: 'missing', error: 'VITE_API_URL not set' }));
    expect(f).not.toHaveBeenCalled();
  });

  it('re-fetches every refreshMs and keeps the last good data if a refresh fails', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.stubEnv('VITE_API_URL', 'http://api');
    const f = vi
      .fn()
      .mockResolvedValueOnce(res(200, market))
      .mockResolvedValueOnce(res(500, { detail: 'boom' }));
    vi.stubGlobal('fetch', f);
    const { result } = renderHook(() => useReliability('kalshi', 'KXFED', { refreshMs: REFRESH_MS }));
    await waitFor(() => expect(result.current.state).toBe('ok'));
    expect(f).toHaveBeenCalledTimes(1);

    await act(async () => {
      vi.advanceTimersByTime(REFRESH_MS);
    });
    await waitFor(() => expect(result.current.stale).toBe(true));
    expect(f).toHaveBeenCalledTimes(2);
    expect(result.current.state).toBe('ok'); // still showing the old data
    expect(result.current.error).toMatch(/500/);
  });
});

describe('<LiveBox>', () => {
  it('shows how to run the API when VITE_API_URL is unset', async () => {
    vi.stubEnv('VITE_API_URL', '');
    render(<LiveBox />);
    const hint = await screen.findByTestId('live-not-configured');
    expect(hint).toHaveTextContent('uvicorn bars.api.app:app --port 8000');
    expect(hint).toHaveTextContent('VITE_API_URL=http://localhost:8000 npm run dev');
    // the form is prefilled with the example market
    expect(screen.getByRole('combobox')).toHaveValue('kalshi');
    expect(screen.getByRole('textbox')).toHaveValue('KXPRESNOMD-28-GNEW');
  });

  it('renders <OddsBars> and the warnings list for the submitted market', async () => {
    vi.stubEnv('VITE_API_URL', 'http://api');
    const live = { ...market, warnings: ['Polymarket book is one-sided', 'Last trade 3 days ago'] };
    const f = vi.fn(async () => res(200, live));
    vi.stubGlobal('fetch', f);
    render(<LiveBox />);
    expect(await screen.findByTestId('odds-bars')).toBeInTheDocument();
    const warnings = screen.getByRole('list', { name: 'Warnings' });
    expect(warnings).toHaveTextContent('Polymarket book is one-sided');
    expect(warnings).toHaveTextContent('Last trade 3 days ago');

    // typing does not fetch; submitting does, with the new venue + id
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole('combobox'), 'polymarket');
    await user.clear(screen.getByRole('textbox'));
    await user.type(screen.getByRole('textbox'), 'will-x-happen');
    expect(f).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: 'Look up' }));
    await waitFor(() => expect(f).toHaveBeenCalledTimes(2));
    expect(f.mock.calls[1][0]).toBe('http://api/v1/reliability?venue=polymarket&id=will-x-happen');
  });

  it('shows the API error text', async () => {
    vi.stubEnv('VITE_API_URL', 'http://api');
    vi.stubGlobal('fetch', vi.fn(async () => res(400, { detail: "venue must be one of ('kalshi', 'polymarket', 'gemini')" })));
    render(<LiveBox />);
    expect(await screen.findByTestId('live-error')).toHaveTextContent(/HTTP 400: venue must be one of/);
  });
});
