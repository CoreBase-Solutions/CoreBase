import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import { api } from './api';

export type CatalogItem = {
  id: string;
  code: string;
  name: string;
  deactivated_at: string | null;
  company_id?: string;
  branch_id?: string;
  unit_of_measure?: string;
};

export const catalogLabel = (item: CatalogItem) => `${item.code} — ${item.name}`;

export function CatalogPicker({
  kind,
  value,
  onChange,
  fieldLabel,
  companyId,
  excludeId,
  includeInactive = false,
}: {
  kind: 'products' | 'warehouses';
  value: CatalogItem | null;
  onChange: (item: CatalogItem | null) => void;
  fieldLabel?: string;
  companyId?: string;
  excludeId?: string;
  includeInactive?: boolean;
}) {
  const { t, language } = useLanguage();
  const [query, setQuery] = useState(''),
    [search, setSearch] = useState('');
  const [rows, setRows] = useState<CatalogItem[]>([]),
    [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  const noun = fieldLabel ?? (kind === 'products' ? 'Product' : 'Warehouse');
  const nounLabel = t(noun).toLocaleLowerCase(language);
  function applySearch() {
    setSearch(query.trim());
    setOffset(0);
    setRetry((value) => value + 1);
  }
  useEffect(() => {
    let active = true;
    setBusy(true);
    setError('');
    api<CatalogItem[]>(
      `/inventory/${kind}?active_only=${!includeInactive}&limit=26&offset=${offset}&q=${encodeURIComponent(search)}${companyId ? `&company_id=${encodeURIComponent(companyId)}` : ''}`,
    )
      .then((data) => {
        if (active) setRows(data);
      })
      .catch((error) => {
        if (active)
          setError(error instanceof Error ? error.message : 'Could not load the catalog.');
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [kind, offset, search, retry, companyId, includeInactive]);
  if (value)
    return (
      <p>
        {t(noun)}: <strong>{catalogLabel(value)}</strong>
        {value.deactivated_at && t(' (inactive)')}{' '}
        <button type="button" onClick={() => onChange(null)}>
          {t('Change {0}', nounLabel)}
        </button>
      </p>
    );
  return (
    <div className="inventory-picker">
      <label>
        {t('Find {0}', nounLabel)}
        <input
          value={query}
          maxLength={100}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
              event.preventDefault();
              applySearch();
            }
          }}
        />
      </label>
      <button type="button" onClick={applySearch}>
        {t('Search {0}', fieldLabel ? nounLabel : t(kind))}
      </button>
      {busy ? (
        <p role="status">{t('Loading {0}…', t(kind))}</p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button type="button" onClick={() => setRetry((v) => v + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <>
          {!rows.length ? (
            <p>{t(includeInactive ? 'No {0} found.' : 'No active {0} found.', t(kind))}</p>
          ) : (
            <label>
              {t(noun)}
              <select
                aria-label={t(noun)}
                value=""
                onChange={(e) => onChange(rows.find((row) => row.id === e.target.value) ?? null)}
              >
                <option value="">{t('Choose a {0}', nounLabel)}</option>
                {rows.slice(0, 25).map((row) => (
                  <option key={row.id} value={row.id} disabled={row.id === excludeId}>
                    {catalogLabel(row)}
                    {row.deactivated_at && t(' (inactive)')}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="inventory-actions">
            <button
              type="button"
              disabled={!offset}
              onClick={() => setOffset((v) => Math.max(0, v - 25))}
            >
              {t('Previous') + ' '}
              {t(kind)}
            </button>
            <button
              type="button"
              disabled={rows.length <= 25}
              onClick={() => setOffset((v) => v + 25)}
            >
              {t('More') + ' '}
              {t(kind)}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
