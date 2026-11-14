import { Localized, useLanguage } from '../../language';
import { useEffect, useState } from 'react';
import { api } from '../../api';
import type { DataRow } from '../../api';
import { CompanyPicker } from '../../company-picker';
import { message } from './types';

export function CatalogForm({
  kind,
  permissions,
  onSaved,
}: {
  kind: 'products' | 'warehouses';
  permissions: string[];
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [code, setCode] = useState(''),
    [name, setName] = useState(''),
    [unit, setUnit] = useState('each');
  const [company, setCompany] = useState<DataRow | null>(null),
    [branch, setBranch] = useState('');
  const [branches, setBranches] = useState<DataRow[]>([]),
    [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(false),
    [lookupError, setLookupError] = useState(''),
    [retry, setRetry] = useState(0);
  const [addUnit, setAddUnit] = useState(false),
    [dimension, setDimension] = useState('count');
  const [branchName, setBranchName] = useState('');
  const tenancy = permissions.includes('corebase.tenancy.manage');
  useEffect(() => {
    if (kind !== 'warehouses' || !company) return;
    let active = true;
    setLoading(true);
    setLookupError('');
    api<DataRow[]>(`/branches?company_id=${company.id}&limit=26&offset=${offset}`)
      .then((rows) => {
        if (active) {
          setBranches(rows);
          if (rows.length === 1 && offset === 0) setBranch(String(rows[0].id));
        }
      })
      .catch((e) => {
        if (active) setLookupError(message(e));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [kind, company, offset, retry]);
  async function reference(type: 'unit' | 'branch') {
    if (busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      if (type === 'unit') {
        await api('/foundation/units', { code: unit.trim(), dimension: dimension.trim() });
        setNotice('Unit registered. You can now save the product.');
        setAddUnit(false);
      } else {
        const row = await api<DataRow>('/branches', {
          company_id: company!.id,
          name: branchName.trim(),
        });
        setBranch(String(row.id));
        setBranches([row]);
        setNotice('Branch created. You can now save the warehouse.');
        setBranchName('');
      }
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        setError('');
        setNotice('');
        if (!code.trim() || !name.trim()) {
          setError('Enter a code and name.');
          return;
        }
        if (kind === 'warehouses' && (!company || !branch)) {
          setError('Choose a company and branch.');
          return;
        }
        setBusy(true);
        try {
          await api(
            `/inventory/${kind}`,
            kind === 'products'
              ? { code: code.trim(), name: name.trim(), unit_of_measure: unit.trim() }
              : {
                  code: code.trim(),
                  name: name.trim(),
                  company_id: company!.id,
                  branch_id: branch,
                },
          );
          onSaved();
        } catch (e) {
          setError(message(e));
        } finally {
          setBusy(false);
        }
      }}
    >
      <fieldset disabled={busy}>
        <label>
          <Localized text={'Code'} />
          <input required maxLength={100} value={code} onChange={(e) => setCode(e.target.value)} />
        </label>
        <label>
          <Localized text={'Name'} />
          <input required maxLength={300} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        {kind === 'products' ? (
          <>
            <label>
              {t('Unit code')}
              <input
                required
                maxLength={50}
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
              />
            </label>
            <p>
              {t(
                'Use an existing unit code, such as each, kg or m. Every movement uses this stock unit.',
              )}
            </p>
            {permissions.includes('corebase.foundation.units.manage') &&
              (addUnit ? (
                <div>
                  <label>
                    {t('Unit dimension')}
                    <input
                      maxLength={50}
                      value={dimension}
                      onChange={(e) => setDimension(e.target.value)}
                    />
                  </label>
                  <p>
                    {t('Examples: count, mass, length. Registering a unit saves it separately.')}
                  </p>
                  <button
                    type="button"
                    disabled={!unit.trim() || !dimension.trim()}
                    onClick={() => reference('unit')}
                  >
                    {t('Register unit')}
                  </button>
                  <button type="button" onClick={() => setAddUnit(false)}>
                    {t('Keep existing unit')}
                  </button>
                </div>
              ) : (
                <button type="button" onClick={() => setAddUnit(true)}>
                  {t('Register a new unit')}
                </button>
              ))}
          </>
        ) : (
          <>
            <CompanyPicker
              value={company}
              onChange={(value) => {
                setCompany(value);
                setBranch('');
                setOffset(0);
              }}
              canSetUp={tenancy}
              invalid={false}
            />
            {company &&
              (loading ? (
                <p role="status">{t('Loading branches…')}</p>
              ) : lookupError ? (
                <p role="alert">
                  {t(lookupError)}{' '}
                  <button type="button" onClick={() => setRetry((v) => v + 1)}>
                    {t('Retry branches')}
                  </button>
                </p>
              ) : (
                <>
                  <label>
                    {t('Branch')}
                    <select value={branch} onChange={(e) => setBranch(e.target.value)}>
                      <option value="">{t('Choose a branch')}</option>
                      {branches.slice(0, 25).map((row) => (
                        <option key={String(row.id)} value={String(row.id)}>
                          {String(row.name)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button
                    type="button"
                    disabled={!offset}
                    onClick={() => {
                      setBranch('');
                      setOffset((v) => Math.max(0, v - 25));
                    }}
                  >
                    {t('Previous branches')}
                  </button>
                  <button
                    type="button"
                    disabled={branches.length <= 25}
                    onClick={() => {
                      setBranch('');
                      setOffset((v) => v + 25);
                    }}
                  >
                    {t('More branches')}
                  </button>
                  {!branches.length && <p>{t('No branches for this company.')}</p>}
                  {tenancy && (
                    <div>
                      <label>
                        {t('New branch name')}
                        <input
                          value={branchName}
                          maxLength={200}
                          onChange={(e) => setBranchName(e.target.value)}
                        />
                      </label>
                      <button
                        type="button"
                        disabled={!branchName.trim()}
                        onClick={() => reference('branch')}
                      >
                        {t('Create branch')}
                      </button>
                    </div>
                  )}
                </>
              ))}
          </>
        )}
        <button type="submit" className="primary">
          {busy ? t('Saving…') : t('Save {0}', t(kind === 'products' ? 'product' : 'warehouse'))}
        </button>
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      {notice && <p role="status">{t(notice)}</p>}
    </form>
  );
}
