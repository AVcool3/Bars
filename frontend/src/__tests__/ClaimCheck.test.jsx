// Tests for <ClaimCheck> (one verified sentence) using the example fixture
// in src/__tests__/fixtures/verify_examples.json (same shape as POST /v1/verify).
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import ClaimCheck from '../components/ClaimCheck.jsx';

const fixture = JSON.parse(fs.readFileSync(path.resolve(__dirname, './fixtures/verify_examples.json'), 'utf8'));
/** The example response with this verdict. */
const byVerdict = (v) => fixture.examples.find((x) => x.response.verdict === v);

afterEach(() => vi.unstubAllGlobals());

describe('<ClaimCheck>', () => {
  it.each([
    ['ok', 'Checks out'],
    ['needs_correction', 'Needs correction'],
    ['cannot_verify', 'Cannot verify'],
  ])('renders the %s verdict as words + icon, not colour alone', (verdict, words) => {
    const ex = byVerdict(verdict);
    render(<ClaimCheck result={ex.response} claim={ex.request.claim} />);
    const banner = screen.getByTestId('verdict-banner');
    expect(within(banner).getByRole('heading')).toHaveTextContent(words);
    expect(banner).toHaveTextContent(ex.response.headline);
    expect(screen.getByTestId('claim-check')).toHaveAttribute('data-verdict', verdict);
    expect(screen.getByText(/Claim checked/)).toBeInTheDocument();
  });

  it('lists every check with a status word', () => {
    const ex = byVerdict('needs_correction');
    render(<ClaimCheck result={ex.response} />);
    const checks = screen.getAllByTestId('check');
    expect(checks).toHaveLength(ex.response.checks.length);
    const price = checks.find((c) => c.getAttribute('data-check') === 'price');
    expect(price).toHaveTextContent('Fail');
    expect(price).toHaveTextContent('Stated probability vs live market');
    expect(price).toHaveTextContent('Stated 58%; a cut of any size adds up to about 64% across buckets (this bucket alone: 58%)');
    const fresh = checks.find((c) => c.getAttribute('data-check') === 'freshness');
    expect(fresh).toHaveTextContent('Pass');
    const terms = checks.find((c) => c.getAttribute('data-check') === 'contract_terms');
    // "cuts rates" covers 25 AND 50 bp; the contract pays only on exactly 25 bp.
    expect(terms).toHaveTextContent('Fail');
    expect(terms).toHaveTextContent('exactly 25 bp');
  });

  it('shows "Unknown" status and a quote with missing bid/ask', () => {
    const ex = byVerdict('cannot_verify');
    const { container } = render(<ClaimCheck result={ex.response} />);
    const price = screen.getAllByTestId('check').find((c) => c.getAttribute('data-check') === 'price');
    expect(price).toHaveTextContent('Unknown');
    const quote = screen.getByTestId('quote');
    // The example market has no trades and no book at all.
    expect(quote).toHaveTextContent('Last–');
    expect(quote).toHaveTextContent('Bid–');
    expect(container.innerHTML).not.toMatch(/NaN|undefined/);
  });

  it('shows the quote, cross-venue equivalence and reasons', () => {
    const ex = byVerdict('needs_correction');
    render(<ClaimCheck result={ex.response} />);
    expect(screen.getByTestId('quote')).toHaveTextContent('Bid57¢');
    const row = screen.getByTestId('xv-row');
    expect(row).toHaveTextContent('Polymarket');
    expect(row).toHaveTextContent('60¢');
    expect(row).toHaveTextContent('Same contract');
    expect(row).toHaveTextContent(/reviewed match/);
    // Kalshi URLs are not guessed (url null), so the title is plain text; the rules are shown.
    expect(screen.queryByRole('link', { name: ex.response.market.title })).not.toBeInTheDocument();
    expect(screen.getByText('Settlement rules')).toBeInTheDocument();
  });

  it('shows the suggested text and copies it', async () => {
    const ex = byVerdict('needs_correction');
    const writeText = vi.fn(async () => {});
    // userEvent.setup() installs its own clipboard stub; replace it with ours afterwards
    const user = userEvent.setup();
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    render(<ClaimCheck result={ex.response} />);
    expect(screen.getByTestId('suggested-text')).toHaveTextContent(ex.response.suggested_text);
    await user.click(screen.getByRole('button', { name: 'Copy' }));
    expect(writeText).toHaveBeenCalledWith(ex.response.suggested_text);
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument();
  });

  it('survives a minimal / partial result', () => {
    const { container } = render(
      <ClaimCheck result={{ verdict: 'weird', checks: [null, { id: 'price', status: 'bogus' }], market: null, quote: null, cross_venue: null }} />,
    );
    expect(screen.getByTestId('verdict-banner')).toHaveTextContent('weird');
    expect(screen.getByTestId('check')).toHaveTextContent('Unknown');
    expect(container.innerHTML).not.toMatch(/NaN|undefined/);
  });

  it('never links to a non-http URL', () => {
    const ex = byVerdict('ok');
    render(<ClaimCheck result={{ ...ex.response, market: { ...ex.response.market, url: 'javascript:alert(1)' } }} />);
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });
});
