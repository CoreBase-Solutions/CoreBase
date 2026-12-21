import {
  IconBuilding,
  IconDeviceDesktop,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconLogout,
  IconMenu2,
  IconMoon,
  IconSearch,
  IconSun,
  IconWifiOff,
  IconX,
} from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { useT } from '../i18n';
import { useTheme } from './ThemeProvider';

export type NavModuleGroup = 'core' | 'commercial' | 'operations' | 'finance';

export interface NavTab {
  id: string;
  label: string;
  icon: ReactNode;
}

export interface NavModule {
  id: string;
  label: string;
  description?: string;
  group?: NavModuleGroup;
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

const SIDEBAR_STORAGE_KEY = 'corebase.sidebarCollapsed';

const GROUP_ORDER: Array<{ id: NavModuleGroup; label: string }> = [
  { id: 'core', label: 'Core' },
  { id: 'commercial', label: 'Commercial' },
  { id: 'operations', label: 'Operations' },
  { id: 'finance', label: 'Finance & Admin' },
];

function readSidebarCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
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
  const [collapsed, setCollapsed] = useState<boolean>(readSidebarCollapsed);
  const [isOffline, setIsOffline] = useState<boolean>(
    typeof navigator !== 'undefined' ? !navigator.onLine : false,
  );

  useEffect(() => {
    const onOnline = () => setIsOffline(false);
    const onOffline = () => setIsOffline(true);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen]);

  function toggleCollapsed() {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? '1' : '0');
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }

  const activeModule = modules.find((m) => m.id === activeModuleId) ?? modules[0];
  const activeTab = activeModule.tabs.find((tab) => tab.id === activeTabId) ?? activeModule.tabs[0];
  const activeCompany = companies.find((c) => c.id === activeCompanyId) ?? companies[0] ?? null;

  const groupedModules = useMemo(() => {
    const hasGroups = modules.some((m) => Boolean(m.group));
    if (!hasGroups) {
      return [{ id: 'core' as NavModuleGroup, label: '', items: modules }];
    }
    return GROUP_ORDER.map((g) => ({
      id: g.id,
      label: g.label,
      items: modules.filter((m) => (m.group ?? 'core') === g.id),
    })).filter((g) => g.items.length > 0);
  }, [modules]);

  function handleSelectModule(mod: NavModule) {
    onNavigate(mod.id, mod.tabs[0].id);
    setMobileOpen(false);
  }

  function handleSelectTab(tabId: string) {
    onNavigate(activeModule.id, tabId);
  }

  function renderSidebar(isMobileDrawer: boolean) {
    const isCompact = !isMobileDrawer && collapsed;

    return (
      <aside
        aria-label={t('Modules')}
        className={`h-full select-none bg-rail text-rail-text flex flex-col border-r border-border transition-[width] duration-200 ${
          isCompact ? 'w-[72px]' : 'w-[248px]'
        }`}
      >
        {/* Brand header */}
        <div
          className={`h-16 shrink-0 flex items-center border-b border-border ${
            isCompact ? 'justify-center px-2' : 'justify-between px-4'
          }`}
        >
          <button
            type="button"
            onClick={() => onNavigate('workspace', 'overview')}
            className="flex items-center gap-3 min-w-0 cursor-pointer text-left"
          >
            <div className="w-9 h-9 shrink-0 rounded-lg bg-primary text-white font-bold text-sm tracking-tight flex items-center justify-center shadow-2xs">
              CB
            </div>
            {!isCompact && (
              <div className="min-w-0 leading-tight">
                <div className="text-[15px] font-bold text-ink tracking-tight truncate">
                  CoreBase
                </div>
                <div className="text-[11px] text-ink-subtle truncate">Enterprise ERP</div>
              </div>
            )}
          </button>

          {isMobileDrawer ? (
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="p-1.5 rounded-md text-ink-muted hover:text-ink hover:bg-rail-hover cursor-pointer"
              aria-label="Close navigation"
            >
              <IconX size={18} />
            </button>
          ) : !isCompact ? (
            <button
              type="button"
              onClick={toggleCollapsed}
              title={t('Collapse sidebar')}
              aria-label={t('Collapse sidebar')}
              className="p-1.5 rounded-md text-ink-subtle hover:text-ink hover:bg-rail-hover cursor-pointer transition-colors"
            >
              <IconLayoutSidebarLeftCollapse size={18} />
            </button>
          ) : null}
        </div>

        {/* Mobile company switcher inside drawer */}
        {isMobileDrawer && companies.length > 0 && (
          <div className="sm:hidden px-3 py-3 border-b border-border">
            <div className="flex items-center gap-2 rounded-lg bg-surface border border-border px-2.5 h-9">
              <IconBuilding size={15} className="text-primary shrink-0" />
              <select
                aria-label={t('Companies')}
                value={activeCompanyId ?? companies[0].id}
                onChange={(e) => onSelectCompany(e.target.value)}
                className="w-full bg-transparent text-xs font-medium text-ink focus:outline-none cursor-pointer"
              >
                {companies.map((c) => (
                  <option key={c.id} value={c.id} className="text-ink bg-surface">
                    {c.code} · {c.name} ({c.currency})
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        {/* Grouped unified module navigation */}
        <nav className="flex-1 min-h-0 overflow-y-auto py-3 px-2.5 space-y-4">
          {groupedModules.map((group) => (
            <div key={group.id} className="space-y-1">
              {!isCompact && group.label && (
                <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-widest text-ink-subtle">
                  {t(group.label)}
                </div>
              )}
              {group.items.map((mod) => {
                const isActive = mod.id === activeModule.id;
                return (
                  <button
                    key={mod.id}
                    type="button"
                    title={t(mod.label)}
                    aria-label={t(mod.label)}
                    aria-current={isActive ? 'page' : undefined}
                    onClick={() => handleSelectModule(mod)}
                    className={`relative w-full flex items-center rounded-lg font-medium transition-all cursor-pointer ${
                      isCompact
                        ? 'justify-center h-11 px-0'
                        : 'justify-between gap-2.5 h-10 px-3 text-[13.5px]'
                    } ${
                      isActive
                        ? 'bg-rail-active text-ink font-semibold shadow-2xs ring-1 ring-border'
                        : 'text-rail-text hover:bg-rail-hover hover:text-ink'
                    }`}
                  >
                    {isActive && !isCompact && (
                      <span className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r bg-primary" />
                    )}
                    <span className="flex items-center gap-3 min-w-0">
                      <span className={`shrink-0 ${isActive ? 'text-primary' : 'text-ink-subtle'}`}>
                        {mod.icon}
                      </span>
                      {!isCompact && <span className="truncate">{t(mod.label)}</span>}
                    </span>
                    {!isCompact && mod.tabs.length > 1 && (
                      <span
                        className={`text-[11px] tabular-nums px-1.5 py-0.5 rounded-md font-medium ${
                          isActive
                            ? 'bg-primary-soft text-primary'
                            : 'bg-surface-subtle text-ink-subtle'
                        }`}
                      >
                        {mod.tabs.length}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        {/* Bottom footer / expand button */}
        <div className="shrink-0 border-t border-border p-3">
          {isCompact ? (
            <button
              type="button"
              onClick={toggleCollapsed}
              title={t('Expand sidebar')}
              aria-label={t('Expand sidebar')}
              className="w-full h-9 rounded-lg flex items-center justify-center text-ink-muted hover:text-ink hover:bg-rail-hover cursor-pointer transition-colors"
            >
              <IconLayoutSidebarLeftExpand size={18} />
            </button>
          ) : (
            <div className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg bg-surface border border-border text-[11px]">
              <div className="min-w-0">
                <div className="text-ink font-semibold truncate">
                  {activeCompany ? `${activeCompany.code} · ${activeCompany.currency}` : 'CoreBase'}
                </div>
                <div className="text-ink-subtle truncate">Enterprise · AZ 2026</div>
              </div>
              <span className="inline-block w-2 h-2 rounded-full bg-success shrink-0" />
            </div>
          )}
        </div>
      </aside>
    );
  }

  return (
    <div className="h-full flex bg-canvas">
      {/* Desktop unified collapsible sidebar */}
      <div className="hidden md:flex h-full shrink-0 no-print">{renderSidebar(false)}</div>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 flex md:hidden no-print"
          role="dialog"
          aria-modal="true"
          aria-label={t('Navigation')}
        >
          <div className="relative z-10 h-full shadow-xl">{renderSidebar(true)}</div>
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
        <header className="h-16 shrink-0 bg-surface border-b border-border px-5 lg:px-8 flex items-center justify-between gap-3 no-print">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              className="md:hidden p-2 rounded-lg border border-border text-ink-muted hover:text-ink cursor-pointer"
            >
              <IconMenu2 size={18} />
            </button>
            <div className="flex items-center gap-2 text-sm min-w-0">
              <span className="text-ink-muted font-medium truncate">{t(activeModule.label)}</span>
              {activeModule.tabs.length > 1 && (
                <>
                  <span className="text-ink-subtle">/</span>
                  <span className="font-semibold text-ink truncate">{t(activeTab.label)}</span>
                </>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {onOpenCommandPalette && (
              <button
                type="button"
                onClick={onOpenCommandPalette}
                title={t('Command Palette')}
                aria-label={t('Command Palette')}
                className="h-9 px-3 rounded-lg border border-border bg-surface-subtle text-ink-muted hover:text-ink hover:border-border-strong inline-flex items-center gap-2 text-xs font-medium cursor-pointer transition-colors"
              >
                <IconSearch size={15} />
                <span className="hidden lg:inline">{t('Search')}</span>
                <kbd className="hidden sm:inline-flex items-center rounded border border-border bg-surface px-1.5 py-0.5 text-[10px] font-mono text-ink-subtle leading-none">
                  Ctrl+K
                </kbd>
              </button>
            )}

            {companies.length > 0 && (
              <div className="hidden sm:flex items-center gap-2 border border-border rounded-lg px-3 h-9 bg-surface-subtle">
                <IconBuilding size={15} className="text-primary shrink-0" />
                <select
                  aria-label={t('Companies')}
                  value={activeCompanyId ?? companies[0].id}
                  onChange={(e) => onSelectCompany(e.target.value)}
                  className="bg-transparent text-xs font-semibold text-ink focus:outline-none cursor-pointer"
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
              className="inline-flex rounded-lg border border-border overflow-hidden text-xs"
              role="group"
              aria-label={t('Appearance')}
            >
              {(
                [
                  { id: 'light', icon: <IconSun size={15} />, label: t('Light mode') },
                  { id: 'system', icon: <IconDeviceDesktop size={15} />, label: t('System theme') },
                  { id: 'dark', icon: <IconMoon size={15} />, label: t('Dark mode') },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  title={opt.label}
                  aria-label={opt.label}
                  aria-pressed={preference === opt.id}
                  onClick={() => setPreference(opt.id)}
                  className={`px-2.5 h-9 inline-flex items-center justify-center transition-colors cursor-pointer ${
                    preference === opt.id
                      ? 'bg-primary text-white'
                      : 'bg-surface text-ink-muted hover:text-ink hover:bg-surface-subtle'
                  }`}
                >
                  {opt.icon}
                </button>
              ))}
            </div>

            <div className="inline-flex rounded-lg border border-border overflow-hidden text-xs">
              <button
                type="button"
                onClick={() => setLocale('en')}
                className={`px-2.5 h-9 font-semibold cursor-pointer ${
                  locale === 'en' ? 'bg-primary text-white' : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLocale('az')}
                className={`px-2.5 h-9 font-semibold cursor-pointer ${
                  locale === 'az' ? 'bg-primary text-white' : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                AZ
              </button>
            </div>

            <div className="hidden xl:flex flex-col text-right leading-tight pl-1">
              <span className="text-xs font-semibold text-ink">{userDisplayName}</span>
              <span className="text-[11px] text-ink-muted">{userEmail}</span>
            </div>

            <button
              type="button"
              onClick={onLogout}
              title={t('Sign out')}
              aria-label={t('Sign out')}
              className="h-9 px-3 rounded-lg border border-border bg-surface text-ink-muted hover:text-danger hover:border-danger/30 inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer transition-colors"
            >
              <IconLogout size={15} />
              <span className="hidden sm:inline">{t('Sign out')}</span>
            </button>
          </div>
        </header>

        {/* Offline status bar for POS / Warehouse mobile & PWA users */}
        {isOffline && (
          <div
            role="status"
            className="shrink-0 bg-warning-soft border-b border-warning/30 text-warning px-5 lg:px-8 py-2 text-xs font-medium flex items-center gap-2 no-print"
          >
            <IconWifiOff size={15} className="shrink-0" />
            <span>
              {t('You are currently offline. Cached screens remain available until connection returns.')}
            </span>
          </div>
        )}

        {/* In-page Module Sub-Tab Bar (moved inside the module workspace) */}
        {activeModule.tabs.length > 1 && (
          <div className="shrink-0 bg-surface/90 backdrop-blur-xs border-b border-border px-5 lg:px-8 no-print">
            <div className="max-w-[1440px] mx-auto flex items-center gap-1.5 overflow-x-auto py-2">
              {activeModule.tabs.map((tab) => {
                const isActive = tab.id === activeTab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => handleSelectTab(tab.id)}
                    aria-current={isActive ? 'page' : undefined}
                    className={`shrink-0 inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-[13.5px] font-medium transition-all cursor-pointer ${
                      isActive
                        ? 'bg-primary-soft text-primary shadow-2xs ring-1 ring-primary/20'
                        : 'text-ink-muted hover:bg-surface-subtle hover:text-ink'
                    }`}
                  >
                    <span className="shrink-0">{tab.icon}</span>
                    <span>{t(tab.label)}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Scrollable executive canvas (expanded to 1440px) */}
        <main className="flex-1 overflow-y-auto cb-canvas-bg px-5 py-6 lg:px-8 lg:py-7">
          <div className="max-w-[1440px] mx-auto">{children}</div>
        </main>
      </div>
    </div>
  );
}
