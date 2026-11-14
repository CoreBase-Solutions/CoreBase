import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import { api } from './api';
import type { DataRow } from './api';

export function CompanyPicker({
  value,
  onChange,
  canSetUp,
  invalid,
  autoSelectSingle = true,
}: {
  value: DataRow | null;
  onChange: (company: DataRow | null) => void;
  canSetUp: boolean;
  invalid: boolean;
  autoSelectSingle?: boolean;
}) {
  const { t } = useLanguage();
  const [rows, setRows] = useState<DataRow[]>([]),
    [offset, setOffset] = useState(0),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    api<DataRow[]>(`/companies?limit=26&offset=${offset}`)
      .then((data) => {
        if (active) {
          setRows(data);
          if (autoSelectSingle && offset === 0 && data.length === 1) onChange(data[0]);
        }
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : 'Could not load companies.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [offset, retry, autoSelectSingle]);
  return (
    <div>
      {loading ? (
        <p role="status">{t('Loading companies…')}</p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button type="button" onClick={() => setRetry((v) => v + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : value ? (
        <p>
          {t('Company:') + ' '}
          <strong>{String(value.name)}</strong>{' '}
          {(rows.length > 1 || offset > 0) && (
            <button type="button" className="text-button" onClick={() => onChange(null)}>
              {t('Change company')}
            </button>
          )}
        </p>
      ) : !rows.length && offset === 0 ? (
        <p>
          {t('No company has been set up.')}{' '}
          {canSetUp ? (
            <a href="/app/company">
              <Localized text={'Set up your company'} />
            </a>
          ) : (
            'Ask your administrator to set up a company.'
          )}
        </p>
      ) : (
        <>
          <label>
            <Localized text={'Company'} />
            <select
              aria-label={t('Company')}
              value=""
              aria-invalid={invalid}
              aria-describedby={invalid ? 'purchase-company-error' : undefined}
              onChange={(event) =>
                onChange(rows.find((row) => row.id === event.target.value) ?? null)
              }
            >
              <option value="">{t('Choose a company')}</option>
              {rows.slice(0, 25).map((row) => (
                <option key={String(row.id)} value={String(row.id)}>
                  {String(row.name)}
                </option>
              ))}
            </select>
          </label>
          <div className="picker-actions">
            <button
              type="button"
              className="secondary"
              disabled={offset === 0}
              onClick={() => setOffset((v) => Math.max(0, v - 25))}
            >
              {t('Previous companies')}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={rows.length <= 25}
              onClick={() => setOffset((v) => v + 25)}
            >
              {t('More companies')}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
