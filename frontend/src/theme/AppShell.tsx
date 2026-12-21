import {
  IconBuilding,
  IconDeviceDesktop,
  IconLogout,
  IconMenu2,
  IconMoon,
  IconSearch,
  IconSun,
  IconX,
} from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { useT } from '../i18n';
import { useTheme } from './ThemeProvider';

export interface NavTab {
  id: string;
  label: string;
  icon: ReactNode;
}

export interface NavModule {
  id: string;
  label: string;
  icon: ReactNode;
  tabs: NavTab[];
}

interface CompanyOption {
  id: string;
  code: string;
  name: string;
  currency: string;
}

interface AppShellProps {
  modules: NavModule[];
  activeModuleId: string;
  activeTabId: string;
  onNavigate: (moduleId: string, tabId: string) => void;
  companies: CompanyOption[];
  activeCompanyId: string | null;
  onSelectCompany: (companyId: string) => void;
  userDisplayName: string;
  userEmail: string;
  onLogout: () => void;
  onOpenCommandPalette?: () => void;
  children: ReactNode;
}

export function AppShell({
  modules,
  activeModuleId,
  activeTabId,
  onNavigate,
  companies,
  activeCompanyId,
  onSelectCompany,
  userDisplayName,
  userEmail,
  onLogout,
  onOpenCommandPalette,
  children,
}: AppShellProps) {
  const { locale, setLocale, t } = useT();
  const { preference, setPreference } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen]);

  const activeModule = modules.find((m) => m.id === activeModuleId) ?? modules[0];
  const activeTab = activeModule.tabs.find((tab) => tab.id === activeTabId) ?? activeModule.tabs[0];

  function handleSelectModule(mod: NavModule) {
    onNavigate(mod.id, mod.tabs[0].id);
  }

  function handleSelectTab(tabId: string) {
    onNavigate(activeModule.id, tabId);
    setMobileOpen(false);
  }

  const sidebarContent = (
    <div className="flex h-full select-none">
      {/* Level 1: Far-left slim dark Tabler module icon rail */}
      <aside
        aria-label="Modules"
        className="w-[60px] shrink-0 bg-rail flex flex-col items-center py-3 border-r border-white/10 min-h-0"
      >
        <div
          title="CoreBase"
          className="w-9 h-9 shrink-0 rounded-md bg-primary text-white font-bold text-sm flex items-center justify-center mb-4 shadow-xs"
        >
          CB
        </div>

        <nav className="flex-1 min-h-0 overflow-y-auto flex flex-col items-center gap-1.5 w-full px-2">
          {modules.map((mod) => {
            const isActive = mod.id === activeModule.id;
            return (
              <button
                key={mod.id}
                type="button"
                title={t(mod.label)}
                aria-label={t(mod.label)}
                aria-current={isActive ? 'page' : undefined}
                onClick={() => handleSelectModule(mod)}
                className={`relative shrink-0 w-10 h-10 rounded-md flex items-center justify-center transition-colors cursor-pointer ${
                  isActive
                    ? 'bg-rail-active text-white shadow-xs'
                    : 'text-rail-text hover:bg-rail-hover hover:text-white'
                }`}
              >
                {mod.icon}
              </button>
            );
          })}
        </nav>
      </aside>

      {/* Level 2: Inner crisp white vertical tabs panel */}
      <aside
        aria-label="Module tabs"
        className="w-[224px] shrink-0 bg-surface border-r border-border flex flex-col"
      >
        <div className="h-14 px-4 flex items-center justify-between border-b border-border">
          <span className="text-sm font-semibold text-ink tracking-tight">
            {t(activeModule.label)}
          </span>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="md:hidden p-1 rounded text-ink-muted hover:text-ink cursor-pointer"
            aria-label="Close navigation"
          >
            <IconX size={18} />
          </button>
        </div>

        {companies.length > 0 && (
          <div className="sm:hidden px-3 py-2.5 border-b border-border bg-surface-subtle/50">
            <div className="flex items-center gap-1.5 border border-border rounded-md px-2 h-8 bg-surface">
              <IconBuilding size={15} className="text-ink-muted shrink-0" />
              <select
                aria-label={t('Companies')}
                value={activeCompanyId ?? companies[0].id}
                onChange={(e) => onSelectCompany(e.target.value)}
                className="w-full bg-transparent text-xs font-medium text-ink focus:outline-none cursor-pointer"
              >
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.code} · {c.name} ({c.currency})
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        <nav className="flex-1 p-2.5 space-y-1 overflow-y-auto">
          {activeModule.tabs.map((tab) => {
            const isActive = tab.id === activeTab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => handleSelectTab(tab.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`relative w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer text-left ${
                  isActive
                    ? 'bg-primary-soft text-primary'
                    : 'text-ink-muted hover:bg-surface-subtle hover:text-ink'
                }`}
              >
                {isActive && (
                  <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-primary" />
                )}
                <span className="shrink-0">{tab.icon}</span>
                <span className="truncate">{t(tab.label)}</span>
              </button>
            );
          })}
        </nav>

        <div className="px-4 py-3 border-t border-border text-[11px] text-ink-subtle">
          CoreBase Enterprise · AZ
        </div>
      </aside>
    </div>
  );

  return (
    <div className="h-full flex bg-canvas">
      {/* Desktop persistent two-level vertical sidebar */}
      <div className="hidden md:flex h-full shrink-0 no-print">{sidebarContent}</div>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 flex md:hidden no-print"
          role="dialog"
          aria-modal="true"
          aria-label={t('Navigation')}
        >
          <div className="relative z-10 h-full shadow-xl">{sidebarContent}</div>
          <div
            className="flex-1 bg-black/60 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
        </div>
      )}

      {/* Main workspace column */}
      <div className="flex-1 min-w-0 flex flex-col h-full">
        {/* Top bar */}
        <header className="h-14 shrink-0 bg-surface border-b border-border px-4 md:px-6 flex items-center justify-between gap-3 no-print">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              className="md:hidden p-1.5 rounded-md border border-border text-ink-muted hover:text-ink cursor-pointer"
            >
              <IconMenu2 size={18} />
            </button>
            <div className="flex items-center gap-1.5 text-sm min-w-0">
              <span className="text-ink-muted truncate">{t(activeModule.label)}</span>
              <span className="text-ink-subtle">/</span>
              <span className="font-medium text-ink truncate">{t(activeTab.label)}</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {onOpenCommandPalette && (
              <button
                type="button"
                onClick={onOpenCommandPalette}
                title={t('Command Palette')}
                aria-label={t('Command Palette')}
                className="h-8 px-2.5 rounded-md border border-border bg-surface-subtle text-ink-muted hover:text-ink hover:border-border-strong inline-flex items-center gap-2 text-xs font-medium cursor-pointer transition-colors"
              >
                <IconSearch size={14} />
                <span className="hidden lg:inline">{t('Search')}</span>
                <kbd className="hidden sm:inline-flex items-center rounded border border-border bg-surface px-1 py-0.5 text-[10px] font-mono text-ink-subtle leading-none">
                  Ctrl+K
                </kbd>
              </button>
            )}

            {companies.length > 0 && (
              <div className="hidden sm:flex items-center gap-1.5 border border-border rounded-md px-2.5 h-8 bg-surface-subtle">
                <IconBuilding size={15} className="text-ink-muted shrink-0" />
                <select
                  aria-label={t('Companies')}
                  value={activeCompanyId ?? companies[0].id}
                  onChange={(e) => onSelectCompany(e.target.value)}
                  className="bg-transparent text-xs font-medium text-ink focus:outline-none cursor-pointer"
                >
                  {companies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code} · {c.name} ({c.currency})
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Theme Switcher: Light / System / Dark */}
            <div
              className="inline-flex rounded-md border border-border overflow-hidden text-xs"
              role="group"
              aria-label={t('Appearance')}
            >
              {(
                [
                  { id: 'light', icon: <IconSun size={14} />, label: t('Light mode') },
                  { id: 'system', icon: <IconDeviceDesktop size={14} />, label: t('System theme') },
                  { id: 'dark', icon: <IconMoon size={14} />, label: t('Dark mode') },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  title={opt.label}
                  aria-label={opt.label}
                  aria-pressed={preference === opt.id}
                  onClick={() => setPreference(opt.id)}
                  className={`px-2 h-8 inline-flex items-center justify-center transition-colors cursor-pointer ${
                    preference === opt.id
                      ? 'bg-primary text-white'
                      : 'bg-surface text-ink-muted hover:text-ink hover:bg-surface-subtle'
                  }`}
                >
                  {opt.icon}
                </button>
              ))}
            </div>

            <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
              <button
                type="button"
                onClick={() => setLocale('en')}
                className={`px-2 h-8 font-medium cursor-pointer ${
                  locale === 'en' ? 'bg-primary text-white' : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLocale('az')}
                className={`px-2 h-8 font-medium cursor-pointer ${
                  locale === 'az' ? 'bg-primary text-white' : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                AZ
              </button>
            </div>

            <div className="hidden md:flex flex-col text-right leading-tight">
              <span className="text-xs font-medium text-ink">{userDisplayName}</span>
              <span className="text-[11px] text-ink-muted">{userEmail}</span>
            </div>

            <button
              type="button"
              onClick={onLogout}
              title={t('Sign out')}
              aria-label={t('Sign out')}
              className="h-8 px-2.5 rounded-md border border-border bg-surface text-ink-muted hover:text-danger hover:border-danger/30 inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer"
            >
              <IconLogout size={15} />
              <span className="hidden sm:inline">{t('Sign out')}</span>
            </button>
          </div>
        </header>

        {/* Scrollable Tabler canvas */}
        <main className="flex-1 overflow-y-auto p-4 lg:p-6">
          <div className="max-w-6xl mx-auto">{children}</div>
        </main>
      </div>
    </div>
  );
}
