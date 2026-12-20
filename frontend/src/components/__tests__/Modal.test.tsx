import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import { ConfirmDialog } from '../ConfirmDialog';
import { Modal } from '../ui';

afterEach(() => {
  document.body.style.overflow = '';
  document.body.classList.remove('cb-modal-open');
});

describe('Modal scroll-lock counter, Escape stack, and focus trap', () => {
  it('maintains body scroll lock across stacked modals and restores previous overflow on final close', () => {
    document.body.style.overflow = 'auto';

    function StackedHarness() {
      const [firstOpen, setFirstOpen] = useState(false);
      const [secondOpen, setSecondOpen] = useState(false);

      return (
        <div>
          <button type="button" onClick={() => setFirstOpen(true)}>
            Open First
          </button>
          <Modal open={firstOpen} onClose={() => setFirstOpen(false)} title="First Modal">
            <button type="button" onClick={() => setSecondOpen(true)}>
              Open Second
            </button>
          </Modal>
          <Modal open={secondOpen} onClose={() => setSecondOpen(false)} title="Second Modal">
            <button type="button" onClick={() => setSecondOpen(false)}>
              Done Second
            </button>
          </Modal>
        </div>
      );
    }

    render(<StackedHarness />);
    expect(document.body.style.overflow).toBe('auto');

    fireEvent.click(screen.getByRole('button', { name: 'Open First' }));
    expect(document.body.style.overflow).toBe('hidden');
    expect(document.body.classList.contains('cb-modal-open')).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Open Second' }));
    expect(document.body.style.overflow).toBe('hidden');
    expect(document.body.classList.contains('cb-modal-open')).toBe(true);

    // Closing the top modal must NOT unlock body scroll while the base modal is still open
    fireEvent.click(screen.getByRole('button', { name: 'Done Second' }));
    expect(document.body.style.overflow).toBe('hidden');
    expect(document.body.classList.contains('cb-modal-open')).toBe(true);

    // Closing the last open modal restores the original overflow ('auto')
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(document.body.style.overflow).toBe('auto');
    expect(document.body.classList.contains('cb-modal-open')).toBe(false);
  });

  it('restores original overflow even when stacked modals close out of order', () => {
    document.body.style.overflow = 'scroll';

    const { rerender } = render(
      <>
        <Modal open={true} onClose={() => {}} title="Base Modal">
          <p>Base</p>
        </Modal>
        <Modal open={true} onClose={() => {}} title="Top Modal">
          <p>Top</p>
        </Modal>
      </>,
    );

    expect(document.body.style.overflow).toBe('hidden');

    // Close base modal first while top modal remains open
    rerender(
      <>
        <Modal open={false} onClose={() => {}} title="Base Modal">
          <p>Base</p>
        </Modal>
        <Modal open={true} onClose={() => {}} title="Top Modal">
          <p>Top</p>
        </Modal>
      </>,
    );
    expect(document.body.style.overflow).toBe('hidden');

    // Close remaining top modal -> original 'scroll' must be restored, not 'hidden'
    rerender(
      <>
        <Modal open={false} onClose={() => {}} title="Base Modal">
          <p>Base</p>
        </Modal>
        <Modal open={false} onClose={() => {}} title="Top Modal">
          <p>Top</p>
        </Modal>
      </>,
    );
    expect(document.body.style.overflow).toBe('scroll');
  });

  it('closes only the topmost modal on Escape', () => {
    const closeFirst = vi.fn();
    const closeSecond = vi.fn();

    const { rerender } = render(
      <>
        <Modal open={true} onClose={closeFirst} title="First Modal">
          <p>First</p>
        </Modal>
        <Modal open={true} onClose={closeSecond} title="Second Modal">
          <p>Second</p>
        </Modal>
      </>,
    );

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(closeSecond).toHaveBeenCalledTimes(1);
    expect(closeFirst).not.toHaveBeenCalled();

    // Once top modal closes, Escape closes the first modal
    rerender(
      <>
        <Modal open={true} onClose={closeFirst} title="First Modal">
          <p>First</p>
        </Modal>
        <Modal open={false} onClose={closeSecond} title="Second Modal">
          <p>Second</p>
        </Modal>
      </>,
    );

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(closeFirst).toHaveBeenCalledTimes(1);
  });

  it('traps Tab and Shift+Tab inside the modal and restores focus on close', () => {
    function FocusHarness() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <button type="button" onClick={() => setOpen(true)}>
            Trigger Button
          </button>
          <Modal open={open} onClose={() => setOpen(false)} title="Focus Trap Modal">
            <input aria-label="First Input" />
            <button type="button" onClick={() => setOpen(false)}>
              Confirm Action
            </button>
          </Modal>
        </div>
      );
    }

    render(<FocusHarness />);
    const trigger = screen.getByRole('button', { name: 'Trigger Button' });
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    fireEvent.click(trigger);

    const closeBtn = screen.getByRole('button', { name: 'Close' });
    const confirmBtn = screen.getByRole('button', { name: 'Confirm Action' });

    // Focus moves into modal on open (first focusable element is Close button)
    expect(document.activeElement).toBe(closeBtn);

    // Shift+Tab from first focusable wraps to last focusable
    fireEvent.keyDown(window, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(confirmBtn);

    // Tab from last focusable wraps back to first focusable
    fireEvent.keyDown(window, { key: 'Tab' });
    expect(document.activeElement).toBe(closeBtn);

    // Closing restores focus back to the trigger button
    fireEvent.click(confirmBtn);
    expect(document.activeElement).toBe(trigger);
  });

  it('renders ConfirmDialog and disables dismissal while loading', () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();

    const { rerender } = render(
      <I18nProvider>
        <ConfirmDialog
          open={true}
          title="Void Invoice"
          message="Are you sure?"
          confirmLabel="Void Invoice"
          variant="danger"
          loading={false}
          onConfirm={onConfirm}
          onCancel={onCancel}
        />
      </I18nProvider>,
    );

    expect(screen.getByRole('dialog', { name: 'Void Invoice' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Void Invoice' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    // While loading, Escape must not trigger onCancel
    rerender(
      <I18nProvider>
        <ConfirmDialog
          open={true}
          title="Void Invoice"
          message="Are you sure?"
          confirmLabel="Void Invoice"
          variant="danger"
          loading={true}
          onConfirm={onConfirm}
          onCancel={onCancel}
        />
      </I18nProvider>,
    );

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onCancel).not.toHaveBeenCalled();
  });
});
