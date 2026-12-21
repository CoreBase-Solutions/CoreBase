import { IconCheck, IconChevronDown, IconLoader2, IconX } from '@tabler/icons-react';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import { useDebouncedValue } from './useDebouncedValue';

export interface ComboboxOption {
  value: string;
  label: string;
  description?: string;
}

export interface AsyncComboboxProps {
  query?: string;
  onQueryChange?: (query: string) => void;
  onDebouncedQueryChange?: (debouncedQuery: string) => void;
  debounceMs?: number;
  options: ComboboxOption[];
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  emptyText?: string;
  loading?: boolean;
  disabled?: boolean;
  clearable?: boolean;
  ariaLabel?: string;
  className?: string;
}

export function AsyncCombobox({
  query: controlledQuery,
  onQueryChange,
  onDebouncedQueryChange,
  debounceMs = 250,
  options,
  value,
  onChange,
  placeholder = 'Search…',
  emptyText = 'No matches',
  loading = false,
  disabled = false,
  clearable = false,
  ariaLabel,
  className = '',
}: AsyncComboboxProps) {
  const listboxId = useId();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [open, setOpen] = useState(false);
  const [internalQuery, setInternalQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);

  const isQueryControlled = controlledQuery !== undefined;
  const searchQuery = isQueryControlled ? controlledQuery : internalQuery;
  const debouncedQuery = useDebouncedValue(searchQuery, debounceMs);

  const onDebouncedRef = useRef(onDebouncedQueryChange);
  useEffect(() => {
    onDebouncedRef.current = onDebouncedQueryChange;
  }, [onDebouncedQueryChange]);

  useEffect(() => {
    onDebouncedRef.current?.(debouncedQuery);
  }, [debouncedQuery]);

  // Close on click outside
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => document.removeEventListener('mousedown', onPointerDown);
  }, [open]);

  const selectedOption = useMemo(
    () => options.find((opt) => opt.value === value) ?? null,
    [options, value],
  );

  // When server-side filtering is used via onQueryChange/onDebouncedQueryChange, render options as provided;
  // when neither callback is supplied, fall back to client-side filtering for convenience.
  const displayedOptions = useMemo(() => {
    if (onQueryChange || onDebouncedQueryChange) return options;
    const q = searchQuery.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (opt) =>
        opt.label.toLowerCase().includes(q) ||
        (opt.description?.toLowerCase().includes(q) ?? false),
    );
  }, [options, onQueryChange, onDebouncedQueryChange, searchQuery]);

  const clampedIndex =
    displayedOptions.length === 0 ? 0 : Math.min(activeIndex, displayedOptions.length - 1);

  function updateQuery(next: string) {
    if (!isQueryControlled) setInternalQuery(next);
    onQueryChange?.(next);
    setActiveIndex(0);
    if (!open) setOpen(true);
  }

  function selectOption(opt: ComboboxOption) {
    onChange(opt.value);
    if (!isQueryControlled) setInternalQuery('');
    setOpen(false);
  }

  function handleKeyDown(e: ReactKeyboardEvent<HTMLInputElement>) {
    if (disabled) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (!open) {
        setOpen(true);
        setActiveIndex(0);
      } else if (displayedOptions.length > 0) {
        setActiveIndex((prev) => (prev + 1) % displayedOptions.length);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (!open) {
        setOpen(true);
        setActiveIndex(Math.max(0, displayedOptions.length - 1));
      } else if (displayedOptions.length > 0) {
        setActiveIndex((prev) => (prev - 1 + displayedOptions.length) % displayedOptions.length);
      }
    } else if (e.key === 'Home' && open) {
      e.preventDefault();
      setActiveIndex(0);
    } else if (e.key === 'End' && open && displayedOptions.length > 0) {
      e.preventDefault();
      setActiveIndex(displayedOptions.length - 1);
    } else if (e.key === 'Enter' && open) {
      e.preventDefault();
      const target = displayedOptions[clampedIndex];
      if (target) selectOption(target);
    } else if (e.key === 'Escape' && open) {
      e.preventDefault();
      setOpen(false);
    }
  }

  const inputValue = open ? searchQuery : (selectedOption?.label ?? searchQuery);

  return (
    <div ref={containerRef} className={`relative ${className}`}>
      <div className="relative flex items-center">
        <input
          ref={inputRef}
          type="text"
          role="combobox"
          aria-label={ariaLabel}
          aria-expanded={open}
          aria-controls={listboxId}
          aria-autocomplete="list"
          aria-activedescendant={
            open && displayedOptions[clampedIndex]
              ? `${listboxId}-opt-${clampedIndex}`
              : undefined
          }
          disabled={disabled}
          placeholder={placeholder}
          value={inputValue}
          onFocus={() => {
            if (!disabled) setOpen(true);
          }}
          onChange={(e) => updateQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          className="w-full h-9 rounded-md border border-border-strong bg-surface pl-3 pr-14 text-sm text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/15 disabled:opacity-50"
        />

        <div className="absolute right-1.5 flex items-center gap-0.5">
          {loading && <IconLoader2 size={14} className="animate-spin text-ink-muted mr-1" />}
          {clearable && value && !disabled && (
            <button
              type="button"
              aria-label="Clear selection"
              onClick={() => {
                onChange('');
                updateQuery('');
                inputRef.current?.focus();
              }}
              className="p-1 rounded text-ink-subtle hover:text-ink cursor-pointer"
            >
              <IconX size={13} />
            </button>
          )}
          <button
            type="button"
            tabIndex={-1}
            disabled={disabled}
            aria-label="Toggle options"
            onClick={() => {
              setOpen((prev) => !prev);
              inputRef.current?.focus();
            }}
            className="p-1 rounded text-ink-muted hover:text-ink cursor-pointer"
          >
            <IconChevronDown size={15} />
          </button>
        </div>
      </div>

      {open && !disabled && (
        <div
          id={listboxId}
          role="listbox"
          className="absolute z-40 mt-1 w-full max-h-60 overflow-y-auto rounded-md border border-border bg-surface shadow-lg py-1"
        >
          {displayedOptions.length === 0 ? (
            <div className="px-3 py-2.5 text-xs text-ink-muted text-center">
              {loading ? 'Loading…' : emptyText}
            </div>
          ) : (
            displayedOptions.map((opt, idx) => {
              const isHighlighted = idx === clampedIndex;
              const isSelected = opt.value === value;
              return (
                <button
                  key={opt.value}
                  id={`${listboxId}-opt-${idx}`}
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => selectOption(opt)}
                  className={`w-full flex items-center justify-between gap-2 px-3 py-1.5 text-left text-sm cursor-pointer ${
                    isHighlighted
                      ? 'bg-primary-soft text-primary'
                      : 'text-ink hover:bg-surface-subtle'
                  }`}
                >
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{opt.label}</span>
                    {opt.description && (
                      <span className="block truncate text-[11px] text-ink-muted">
                        {opt.description}
                      </span>
                    )}
                  </span>
                  {isSelected && <IconCheck size={14} className="shrink-0 text-primary" />}
                </button>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}
