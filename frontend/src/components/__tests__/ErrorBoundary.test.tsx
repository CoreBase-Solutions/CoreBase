import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ErrorBoundary } from '../ErrorBoundary';

function ExplodingChild({ shouldThrow }: { shouldThrow: boolean }) {
  if (shouldThrow) {
    throw new Error('Chunk load failure');
  }
  return <div>Recovered content</div>;
}

describe('ErrorBoundary', () => {
  it('renders fallback UI on child crash and recovers on retry', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    let shouldThrow = true;

    function Harness() {
      return (
        <ErrorBoundary title="Page crashed">
          <ExplodingChild shouldThrow={shouldThrow} />
        </ErrorBoundary>
      );
    }

    const { rerender } = render(<Harness />);
    expect(screen.getByText('Page crashed')).toBeInTheDocument();
    expect(screen.getByText('Chunk load failure')).toBeInTheDocument();

    shouldThrow = false;
    rerender(<Harness />);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(screen.getByText('Recovered content')).toBeInTheDocument();
    consoleSpy.mockRestore();
  });
});
