import type { ModuleId } from './design';

export function Logo() {
  return (
    <span className="brand">
      <svg width="34" height="36" viewBox="0 0 34 36" aria-hidden="true">
        <path fill="#aa83a3" d="M17 2 31 10 17 18 3 10Z" />
        <path fill="#795773" d="m3 10 14 8v16L3 26Z" />
        <path fill="#61435d" d="m17 18 14-8v16l-14 8Z" />
      </svg>
      <span>
        Core<span>Base</span>
      </span>
    </span>
  );
}

export function ModuleIcon({ kind, small = false }: { kind: ModuleId; small?: boolean }) {
  const ink = '#c19ab8',
    dark = '#10182b',
    muted = '#8e6987';
  return (
    <span className={`module-icon ${small ? 'small' : ''}`}>
      <svg viewBox="0 0 80 80" aria-hidden="true">
        {kind === 'fleet' && (
          <>
            <path fill={ink} d="M13 32h35v-7h10l12 14v14H12V35z" />
            <circle fill={dark} cx="24" cy="53" r="7" />
            <circle fill={dark} cx="58" cy="53" r="7" />
            <path fill={dark} d="M52 31h5l7 9H52z" />
          </>
        )}
        {kind === 'maintenance' && (
          <path
            fill={ink}
            d="M52 12a17 17 0 0 0-18 22L15 53a8 8 0 0 0 12 12l19-19a17 17 0 0 0 22-18l-12 10-9-8z"
          />
        )}
        {kind === 'projects' && (
          <>
            <rect x="15" y="14" width="50" height="54" rx="7" fill={ink} />
            <path
              d="m25 32 5 5 9-11m-14 23 5 5 9-11M44 32h12M44 49h12"
              stroke={dark}
              strokeWidth="4"
              fill="none"
            />
          </>
        )}
        {kind === 'hr' && (
          <>
            <circle cx="40" cy="23" r="7" fill="#ff8500" />
            <circle cx="19" cy="35" r="6" fill={muted} />
            <circle cx="61" cy="35" r="6" fill={muted} />
            <path d="M10 58v-8a9 9 0 0 1 18 0v8Zm42 0v-8a9 9 0 0 1 18 0v8Z" fill={muted} />
            <path d="M26 58V48a14 14 0 0 1 28 0v10Z" fill={ink} />
          </>
        )}
        {kind === 'crm' && (
          <>
            <rect x="16" y="9" width="45" height="59" rx="7" fill={ink} />
            {[20, 35, 50].map((y, i) => (
              <rect
                key={y}
                x="61"
                y={y}
                width="8"
                height="8"
                rx="2"
                fill={i === 1 ? '#ff8500' : muted}
              />
            ))}
            <circle cx="38" cy="29" r="8" fill={dark} />
            <path d="M24 53v-4a14 14 0 0 1 28 0v4Z" fill={dark} />
            <path d="M29 61h18" stroke={dark} strokeWidth="3" />
          </>
        )}
        {kind === 'helpdesk' && (
          <>
            <path d="M17 43V31a23 23 0 0 1 46 0v12" stroke={muted} strokeWidth="5" fill="none" />
            <rect x="12" y="30" width="8" height="18" rx="4" fill={ink} />
            <rect x="60" y="30" width="8" height="18" rx="4" fill={ink} />
            <path d="M40 22a17 17 0 0 1 17 17v10L62 69 44 57h-4a17 17 0 0 1 0-35" fill={ink} />
            <path
              d="M35 35a6 6 0 1 1 10 5l-4 4v3"
              stroke={dark}
              strokeWidth="4"
              fill="none"
              strokeLinecap="round"
            />
            <circle cx="41" cy="52" r="2" fill="#ff8500" />
          </>
        )}
        {kind === 'dashboard' && (
          <>
            <path d="M13 11a25 25 0 0 1 25 25H13Z" fill={ink} />
            <rect x="43" y="23" width="6" height="13" rx="2" fill={muted} />
            <rect x="53" y="17" width="6" height="19" rx="2" fill={muted} />
            <rect x="63" y="11" width="6" height="25" rx="2" fill="#ff8500" />
            <circle cx="25" cy="55" r="10" stroke={ink} strokeWidth="6" fill="none" />
            <rect x="43" y="44" width="26" height="24" rx="3" fill={muted} />
            <path d="m47 62 6-9 6 4 6-9" fill="none" stroke={ink} strokeWidth="3" />
          </>
        )}
        {kind === 'automation' && (
          <>
            <path d="M40 12V6" stroke={ink} strokeWidth="3" />
            <circle cx="40" cy="6" r="4" fill="#ff8500" />
            <rect x="15" y="19" width="50" height="38" rx="14" fill={ink} />
            <path d="m22 53-4 16 19-13" fill={ink} />
            <rect x="10" y="31" width="5" height="14" rx="2" fill={muted} />
            <rect x="65" y="31" width="5" height="14" rx="2" fill={muted} />
            <rect x="28" y="30" width="5" height="11" rx="3" fill={dark} />
            <rect x="48" y="30" width="5" height="11" rx="3" fill={dark} />
            <path d="M34 47q6 5 12 0" fill="none" stroke={dark} strokeWidth="2" />
          </>
        )}
        {kind === 'sales' && (
          <>
            <path d="M13 22h31l23 23-23 23-31-31Z" fill={ink} />
            <circle cx="27" cy="33" r="5" fill={dark} />
            <path d="m36 49 6 6 12-13" stroke={dark} strokeWidth="4" fill="none" />
          </>
        )}
        {kind === 'purchase' && (
          <>
            <path
              d="M11 18h10l9 34h28"
              stroke={muted}
              strokeWidth="5"
              fill="none"
              strokeLinecap="round"
            />
            <path d="M23 25h45l-7 21H29Z" fill={ink} />
            <circle cx="33" cy="63" r="5" fill={ink} />
            <circle cx="55" cy="63" r="5" fill={ink} />
          </>
        )}
        {kind === 'inventory' && (
          <>
            <path d="m40 12 28 16-28 16-28-16Z" fill={ink} />
            <path d="m12 32 26 15v23L12 55Z" fill={muted} />
            <path d="m42 47 26-15v23L42 70Z" fill={ink} />
          </>
        )}
        {kind === 'accounting' && (
          <>
            <rect x="19" y="12" width="42" height="56" rx="8" fill={ink} />
            <rect x="27" y="21" width="26" height="11" rx="2" fill={dark} />
            <path
              d="M29 42h2m8 0h2m8 0h2M29 51h2m8 0h2m8 0h2M29 60h2m8 0h2m8 0h2"
              stroke={dark}
              strokeWidth="4"
              strokeLinecap="round"
            />
          </>
        )}
      </svg>
    </span>
  );
}

export function Icon({ name }: { name: string }) {
  const paths: Record<string, string> = {
    plus: 'M12 5v14M5 12h14',
    user: 'M20 21v-2a7 7 0 0 0-14 0v2M13 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M4 8v6M1 11h6',
    briefcase: 'M4 7h16v14H4zM8 7V3h8v4M9 7v14M15 7v14',
    phone: 'M5 3h4l2 5-3 2a14 14 0 0 0 6 6l2-3 5 2v4c-10 4-20-6-16-16Z',
    bell: 'M18 8a6 6 0 0 0-12 0v7l-2 3h16l-2-3ZM10 21h4',
    chevron: 'm8 10 4 4 4-4',
    home: 'm3 11 9-8 9 8M5 10v11h14V10M9 21v-7h6v7',
    download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
    settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M9 2h6l1 4 4 1 2 5-3 3v5l-5 2-3-3H6l-4-5 3-4V5Z',
    book: 'M12 5v16M2 4c4-1 7-1 10 1 3-2 6-2 10-1v16c-4-1-7-1-10 1-3-2-6-2-10-1Z',
    inbox: 'M5 3h14l3 11v7H2v-7ZM2 14h6l2 3h4l2-3h6',
    calendar: 'M4 5h16v16H4ZM8 2v6M16 2v6M4 10h16',
    file: 'M5 2h9l5 5v15H5ZM14 2v6h5M8 12h8M8 16h8',
    flow: 'M8 2h8v6H8ZM2 16h8v6H2ZM14 16h8v6h-8ZM12 8v4M6 16v-4h12v4',
    close: 'm6 6 12 12M6 18 18 6',
    check: 'm5 12 4 4L19 6',
    search: 'M21 21l-6-6M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14',
    logout: 'M9 3H3v18h6M10 12h12m-5-5 5 5-5 5',
    refresh: 'M20 7v-5l-3 3a8 8 0 1 0 3 10M20 7h-5',
  };
  return (
    <svg
      className="icon"
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name] ?? paths.file} />
    </svg>
  );
}
