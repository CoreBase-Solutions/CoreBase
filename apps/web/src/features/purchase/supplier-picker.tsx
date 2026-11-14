import { Localized, useLanguage } from '../../language';
import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from '../../api';
import { supplierName } from './types';
import type { Supplier } from './types';

export async function findActiveSupplier(partyId: string): Promise<Supplier | null> {
  const [supplier] = await api<Supplier[]>(
    `/purchase/vendors?party_id=${partyId}&active=true&limit=1`,
  );
  return supplier ?? null;
}

export function SupplierPicker({
  value,
  onChange,
  canCreate,
  onBusy,
  invalid = false,
  includeInactive = false,
}: {
  value: Supplier | null;
  onChange: (supplier: Supplier | null) => void;
  canCreate: boolean;
  onBusy?: (busy: boolean) => void;
  invalid?: boolean;
  includeInactive?: boolean;
}) {
  const { t } = useLanguage();
  const [query, setQuery] = useState(''),
    [offset, setOffset] = useState(0),
    [rows, setRows] = useState<Supplier[]>([]),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  const [creating, setCreating] = useState(false),
    [name, setName] = useState(''),
    [busy, setBusy] = useState(false),
    [createError, setCreateError] = useState(''),
    [uncertain, setUncertain] = useState(false);
  const submitting = useRef(false),
    input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    setRows([]);
    const timer = setTimeout(() => {
      api<Supplier[]>(
        `/purchase/vendors?${includeInactive ? '' : 'active=true&'}limit=26&offset=${offset}&q=${encodeURIComponent(query)}`,
      )
        .then((data) => {
          if (active) setRows(data);
        })
        .catch((e) => {
          if (active) setError(e instanceof Error ? e.message : 'Could not load suppliers.');
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 200);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [query, offset, retry, includeInactive]);
  async function create() {
    if (submitting.current || uncertain) return;
    if (!name.trim()) {
      setCreateError('Enter a supplier name.');
      input.current?.focus();
      return;
    }
    submitting.current = true;
    setBusy(true);
    onBusy?.(true);
    setCreateError('');
    try {
      const supplier = await api<Supplier>('/purchase/vendors', { org_name: name.trim() });
      onChange(supplier);
      setCreating(false);
    } catch (e) {
      const unknown = !(e instanceof ApiError) || e.status >= 500;
      setUncertain(unknown);
      setCreateError(
        unknown
          ? 'We could not confirm whether the supplier was saved. Check suppliers before creating another.'
          : e.message,
      );
    } finally {
      submitting.current = false;
      setBusy(false);
      onBusy?.(false);
    }
  }
  if (value)
    return (
      <p>
        {t('Supplier:') + ' '}
        <strong>{supplierName(value)}</strong>{' '}
        <button type="button" className="text-button" onClick={() => onChange(null)}>
          <Localized text={'Change supplier'} />
        </button>
      </p>
    );
  return (
    <div>
      <label>
        <Localized text={'Search suppliers'} />
        <input
          value={query}
          maxLength={200}
          onChange={(event) => {
            setQuery(event.target.value);
            setOffset(0);
          }}
        />
      </label>
      {loading ? (
        <p role="status">{t('Finding suppliers…')}</p>
      ) : error ? (
        <p role="alert">
          {t(error)}{' '}
          <button type="button" onClick={() => setRetry((v) => v + 1)}>
            <Localized text={'Try again'} />
          </button>
        </p>
      ) : (
        <label>
          <Localized text={'Supplier'} />
          <select
            aria-label={t('Supplier')}
            value=""
            aria-invalid={invalid}
            aria-describedby={invalid ? 'purchase-supplier-error' : undefined}
            onChange={(event) =>
              onChange(rows.find((row) => row.id === event.target.value) ?? null)
            }
          >
            <option value="">
              {rows.length ? t('Choose a supplier') : t('No matching suppliers')}
            </option>
            {rows.slice(0, 25).map((row) => (
              <option value={row.id} key={row.id}>
                {supplierName(row)}
                {row.vendor_code ? ` (${row.vendor_code})` : ''}
                {row.deactivated_at ? t(' (archived)') : ''}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="purchase-actions">
        <button
          type="button"
          className="secondary"
          disabled={loading || offset === 0}
          onClick={() => setOffset((v) => Math.max(0, v - 25))}
        >
          {t('Previous suppliers')}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={loading || !!error || rows.length <= 25}
          onClick={() => setOffset((v) => v + 25)}
        >
          {t('More suppliers')}
        </button>
      </div>
      {canCreate &&
        (creating ? (
          <div role="group" aria-label={t('New supplier')}>
            <p>{t('The supplier is saved separately, even if you cancel the order.')}</p>
            <label>
              {t('Supplier name')}
              <input
                ref={input}
                value={name}
                maxLength={300}
                disabled={busy || uncertain}
                onChange={(event) => setName(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    void create();
                  }
                }}
              />
            </label>
            {createError && (
              <p role="alert" className="form-error">
                {t(createError)}
              </p>
            )}
            <div className="purchase-actions">
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => {
                  setCreating(false);
                  setRetry((v) => v + 1);
                }}
              >
                {uncertain ? t('Check suppliers') : t('Cancel supplier')}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy || uncertain}
                onClick={() => void create()}
              >
                {busy ? t('Saving supplier…') : t('Save supplier')}
              </button>
            </div>
          </div>
        ) : (
          <button
            type="button"
            className="text-button"
            disabled={uncertain}
            onClick={() => {
              setCreating(true);
              requestAnimationFrame(() => input.current?.focus());
            }}
          >
            <Localized text={'New supplier'} />
          </button>
        ))}
    </div>
  );
}
