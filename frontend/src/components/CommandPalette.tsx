import { IconCornerDownLeft, IconSearch } from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import { createPortal } from 'react-dom';
import { useT } from '../i18n';
import type { NavModule } from '../theme/AppShell';

export interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  modules: NavModule[];
  onNavigate: (moduleId: string, tabId: string) => void;
}

interface PaletteEntry {
  key: string;
  moduleId: string;
  tabId: string;
  moduleLabel: string;
  tabLabel: string;
  searchHaystack: string;
  icon: NavModule['tabs'][number]['icon'];
}

export function CommandPalette({
  open,
  onOpenChange,
  modules,
  onNavigate,
}: CommandPaletteProps) {
  const { t } = useT();
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const openRef = useRef(open);
  const onOpenChangeRef = useRef(onOpenChange);

  useEffect(() => {
    openRef.current = open;
    onOpenChangeRef.current = onOpenChange;
  }, [open, onOpenChange]);

  // Global Ctrl+K / Cmd+K shortcut
  useEffect(() => {
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        const nextOpen = !openRef.current;
        if (nextOpen) {
          setQuery('');
          setActiveIndex(0);
        }
        onOpenChangeRef.current(nextOpen);
      } else if (e.key === 'Escape' && openRef.current) {
        e.preventDefault();
        onOpenChangeRef.current(false);
      }
    };
    window.addEventListener('keydown', onGlobalKeyDown);
    return () => window.removeEventListener('keydown', onGlobalKeyDown);
  }, []);

  useEffect(() => {
    if (open) {
      inputRef.current?.focus();
    }
  }, [open]);

  const entries = useMemo<PaletteEntry[]>(() => {
    const list: PaletteEntry[] = [];
    for (const mod of modules) {
      const modLabel = t(mod.label);
      for (const tab of mod.tabs) {
        const tabLabel = t(tab.label);
        list.push({
          key: `${mod.id}/${tab.id}`,
          moduleId: mod.id,
          tabId: tab.id,
          moduleLabel: modLabel,
          tabLabel,
          searchHaystack: `${mod.label} ${tab.label} ${modLabel} ${tabLabel} ${mod.id} ${tab.id}`.toLowerCase(),
          icon: tab.icon,
        });
      }
    }
    return list;
  }, [modules, t]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return entries;
    return entries.filter((entry) => entry.searchHaystack.includes(q));
  }, [entries, query]);

  const clampedIndex = filtered.length === 0 ? 0 : Math.min(activeIndex, filtered.length - 1);

  function closePalette() {
    setQuery('');
    setActiveIndex(0);
    onOpenChange(false);
  }

  function selectEntry(entry: PaletteEntry) {
    onNavigate(entry.moduleId, entry.tabId);
    closePalette();
  }

  function handleKeyDown(e: ReactKeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (filtered.length > 0) {
        setActiveIndex((prev) => (prev + 1) % filtered.length);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (filtered.length > 0) {
        setActiveIndex((prev) => (prev - 1 + filtered.length) % filtered.length);
      }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const target = filtered[clampedIndex];
      if (target) selectEntry(target);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      closePalette();
    }
  }

  if (!open) return null;

  const dialog = (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 backdrop-blur-[1px] pt-[12vh] px-4 no-print"
      role="dialog"
      aria-modal="true"
      aria-label={t('Command Palette')}
      onClick={(e) => {
        if (e.target === e.currentTarget) closePalette();
      }}
    >
      <div className="w-full max-w-lg rounded-lg bg-surface border border-border shadow-xl overflow-hidden">
        <div className="flex items-center gap-2.5 px-3.5 h-12 border-b border-border">
          <IconSearch size={17} className="text-ink-muted shrink-0" />
          <input
            ref={inputRef}
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls="cb-command-palette-list"
            aria-activedescendant={
              filtered[clampedIndex] ? `cb-cmd-${filtered[clampedIndex].key}` : undefined
            }
            placeholder={t('Jump to page or module…')}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={handleKeyDown}
            className="w-full bg-transparent text-sm text-ink placeholder:text-ink-subtle focus:outline-none"
          />
          <kbd className="hidden sm:inline-flex items-center rounded border border-border bg-surface-subtle px-1.5 py-0.5 text-[10px] font-medium text-ink-muted">
            ESC
          </kbd>
        </div>

        <div
          id="cb-command-palette-list"
          role="listbox"
          className="max-h-80 overflow-y-auto py-1.5"
        >
          {filtered.length === 0 ? (
            <div className="py-8 px-4 text-center text-xs text-ink-muted">
              {t('No matching pages found.')}
            </div>
          ) : (
            filtered.map((entry, idx) => {
              const isActive = idx === clampedIndex;
              return (
                <button
                  key={entry.key}
                  id={`cb-cmd-${entry.key}`}
                  type="button"
                  role="option"
                  aria-selected={isActive}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => selectEntry(entry)}
                  className={`w-full flex items-center justify-between gap-3 px-3.5 py-2 text-left text-sm cursor-pointer transition-colors ${
                    isActive
                      ? 'bg-primary-soft text-primary'
                      : 'text-ink hover:bg-surface-subtle'
                  }`}
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    <span className="shrink-0 text-ink-muted">{entry.icon}</span>
                    <span className="font-medium truncate">{entry.tabLabel}</span>
                    <span className="text-xs text-ink-subtle truncate">
                      {entry.moduleLabel}
                    </span>
                  </span>
                  {isActive && <IconCornerDownLeft size={14} className="shrink-0 text-primary" />}
                </button>
              );
            })
          )}
        </div>

        <div className="flex items-center justify-between px-3.5 py-2 border-t border-border bg-surface-subtle/60 text-[11px] text-ink-muted">
          <span>↑↓ {t('Navigate')}</span>
          <span>↵ {t('Open')}</span>
          <span>ESC {t('Close')}</span>
        </div>
      </div>
    </div>
  );

  if (typeof document !== 'undefined' && document.body) {
    return createPortal(dialog, document.body);
  }
  return dialog;
}
