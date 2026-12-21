import { act, fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import type { NavModule } from '../../theme/AppShell';
import { CommandPalette } from '../CommandPalette';
import { ToastProvider, useToast } from '../ToastProvider';

afterEach(() => {
  vi.useRealTimers();
});

function ToastTrigger() {
  const toast = useToast();
  return (
    <div>
      <button type="button" onClick={() => toast.success('Invoice issued')}>
        Show Success
      </button>
      <button type="button" onClick={() => toast.error('Network failure')}>
        Show Error
      </button>
      <button type="button" onClick={() => toast.info('MFA setup ready')}>
        Show Info
      </button>
    </div>
  );
}

describe('ToastProvider', () => {
  it('renders success, error, and info toasts in an aria-live polite region and auto-dismisses after 4s', () => {
    vi.useFakeTimers();

    render(
      <ToastProvider>
        <ToastTrigger />
      </ToastProvider>,
    );

    const liveRegion = document.querySelector('[aria-live="polite"]');
    expect(liveRegion).not.toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Show Success' }));
    fireEvent.click(screen.getByRole('button', { name: 'Show Error' }));
    fireEvent.click(screen.getByRole('button', { name: 'Show Info' }));

    expect(screen.getByText('Invoice issued')).toBeInTheDocument();
    expect(screen.getByText('Network failure')).toBeInTheDocument();
    expect(screen.getByText('MFA setup ready')).toBeInTheDocument();

    // Not dismissed before 4000ms
    act(() => {
      vi.advanceTimersByTime(3900);
    });
    expect(screen.getByText('Invoice issued')).toBeInTheDocument();

    // Auto-dismissed at 4000ms
    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(screen.queryByText('Invoice issued')).not.toBeInTheDocument();
    expect(screen.queryByText('Network failure')).not.toBeInTheDocument();
    expect(screen.queryByText('MFA setup ready')).not.toBeInTheDocument();
  });

  it('supports manual dismissal via close button', () => {
    render(
      <ToastProvider durationMs={0}>
        <ToastTrigger />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Show Success' }));
    expect(screen.getByText('Invoice issued')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Dismiss notification' }));
    expect(screen.queryByText('Invoice issued')).not.toBeInTheDocument();
  });
});

const sampleModules: NavModule[] = [
  {
    id: 'workspace',
    label: 'Workspace',
    icon: <span>W</span>,
    tabs: [
      { id: 'overview', label: 'Overview', icon: <span>O</span> },
      { id: 'parties', label: 'Parties', icon: <span>P</span> },
    ],
  },
  {
    id: 'invoicing',
    label: 'Invoicing',
    icon: <span>I</span>,
    tabs: [
      { id: 'invoices', label: 'Invoices', icon: <span>Inv</span> },
      { id: 'payments', label: 'Payments', icon: <span>Pay</span> },
    ],
  },
  {
    id: 'settings',
    label: 'Settings',
    icon: <span>S</span>,
    tabs: [{ id: 'account', label: 'Account', icon: <span>Acc</span> }],
  },
];

function PaletteHarness({ onNavigate }: { onNavigate: (m: string, t: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <I18nProvider>
      <button type="button" onClick={() => setOpen(true)}>
        Open Palette
      </button>
      <CommandPalette
        open={open}
        onOpenChange={setOpen}
        modules={sampleModules}
        onNavigate={onNavigate}
      />
    </I18nProvider>
  );
}

describe('CommandPalette', () => {
  it('opens with Ctrl+K, filters routes, navigates with ArrowDown/ArrowUp/Enter, and closes with Escape', () => {
    const onNavigate = vi.fn();
    render(<PaletteHarness onNavigate={onNavigate} />);

    expect(screen.queryByRole('dialog', { name: 'Command Palette' })).not.toBeInTheDocument();

    // Open with Ctrl+K
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
    expect(screen.getByRole('dialog', { name: 'Command Palette' })).toBeInTheDocument();

    const input = screen.getByRole('combobox');
    expect(document.activeElement).toBe(input);

    // Filter to Invoicing pages (Invoices + Payments)
    fireEvent.change(input, { target: { value: 'invoicing' } });
    const options = screen.getAllByRole('option');
    expect(options).toHaveLength(2);
    expect(options[0]).toHaveAttribute('aria-selected', 'true');

    // ArrowDown moves to Payments, ArrowUp moves back to Invoices, ArrowDown again to Payments
    fireEvent.keyDown(input, { key: 'ArrowDown' });
    expect(screen.getAllByRole('option')[1]).toHaveAttribute('aria-selected', 'true');

    fireEvent.keyDown(input, { key: 'ArrowUp' });
    expect(screen.getAllByRole('option')[0]).toHaveAttribute('aria-selected', 'true');

    fireEvent.keyDown(input, { key: 'ArrowDown' });
    fireEvent.keyDown(input, { key: 'Enter' });

    expect(onNavigate).toHaveBeenCalledTimes(1);
    expect(onNavigate).toHaveBeenCalledWith('invoicing', 'payments');
    expect(screen.queryByRole('dialog', { name: 'Command Palette' })).not.toBeInTheDocument();

    // Re-open with Cmd+K and close with Escape
    fireEvent.keyDown(window, { key: 'k', metaKey: true });
    expect(screen.getByRole('dialog', { name: 'Command Palette' })).toBeInTheDocument();

    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'Command Palette' })).not.toBeInTheDocument();
  });
});
