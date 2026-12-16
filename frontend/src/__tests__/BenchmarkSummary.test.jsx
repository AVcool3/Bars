// Tests for <BenchmarkSummary>: renders the committed benchmark numbers and
// hides itself when the data file is missing or malformed.
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import BenchmarkSummary, { isBenchmarkData } from '../components/BenchmarkSummary.jsx';
import data from './fixtures/benchmark.json';

describe('<BenchmarkSummary>', () => {
  it('shows the headline numbers from the real results', () => {
    render(<BenchmarkSummary data={data} />);
    expect(screen.getByTestId('bench-false-alarms')).toHaveTextContent(
      `${data.test.flagged_correct} of ${data.test.correct}`,
    );
    expect(screen.getByTestId('bench-injected')).toHaveTextContent(`of ${data.test.injected.n}`);
    expect(screen.getByTestId('bench-real-errors')).toHaveTextContent('too few to measure');
    expect(screen.getByTestId('bench-errors')).toHaveTextContent('of 119');
  });

  it('renders nothing for missing or broken data', () => {
    const { container } = render(<BenchmarkSummary data={{ test: {} }} />);
    expect(container).toBeEmptyDOMElement();
    expect(isBenchmarkData(null)).toBe(false);
  });
});
