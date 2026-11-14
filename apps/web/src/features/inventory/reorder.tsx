import { useLanguage } from '../../language';
import { useEffect, useState } from 'react';
import { api } from '../../api';
import { Panel } from '../../components';
import { displayDecimal } from '../../money';
import { CatalogPicker } from '../../inventory-picker';
import { message } from './types';
import type { CatalogItem } from './types';

const policies = '/inventory/reorder-policies';
type Policy = { reorder_point: string };

export function ReorderPoints() {
  const { t } = useLanguage();
  const [warehouse, setWarehouse] = useState<CatalogItem | null>(null);
  const [product, setProduct] = useState<CatalogItem | null>(null);
  const [saving, setSaving] = useState(false);
  return (
    <Panel title="Manage a reorder point">
      <p>{t('Select a warehouse and product to set the stock level at which to reorder.')}</p>
      <fieldset disabled={saving} aria-label={t('Warehouse and product')}>
        <CatalogPicker
          kind="warehouses"
          value={warehouse}
          onChange={setWarehouse}
          includeInactive
        />
        <CatalogPicker kind="products" value={product} onChange={setProduct} includeInactive />
      </fieldset>
      {warehouse && product && (
        <ReorderPointForm
          key={`${warehouse.id}/${product.id}`}
          warehouse={warehouse}
          product={product}
          saving={saving}
          setSaving={setSaving}
        />
      )}
    </Panel>
  );
}

function ReorderPointForm({
  warehouse,
  product,
  saving,
  setSaving,
}: {
  warehouse: CatalogItem;
  product: CatalogItem;
  saving: boolean;
  setSaving: (saving: boolean) => void;
}) {
  const { t } = useLanguage();
  const path = `${policies}/${warehouse.id}/${product.id}`;
  const inactive = Boolean(warehouse.deactivated_at || product.deactivated_at);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [point, setPoint] = useState('');
  const [loading, setLoading] = useState(true);
  const [needsReload, setNeedsReload] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [confirmRemoval, setConfirmRemoval] = useState(false);
  const currentPoint = policy ? displayDecimal(policy.reorder_point) : '';

  useEffect(() => {
    let active = true;
    api<Policy | null>(path)
      .then((data) => {
        if (!active) return;
        setPolicy(data);
        setPoint(data ? displayDecimal(data.reorder_point) : '');
      })
      .catch((e) => {
        if (!active) return;
        setError(message(e));
        setNeedsReload(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [path, attempt]);

  async function change(remove: boolean) {
    if (saving || needsReload || loading) return;
    setError('');
    setNotice('');
    const value = point.trim();
    if (!remove && (inactive || !value || value === currentPoint)) return;
    if (!remove && !/^-?\d{1,14}(?:\.\d{1,6})?$/.test(value)) {
      setError('Enter a number with up to 14 whole and 6 decimal digits.');
      return;
    }
    setSaving(true);
    try {
      const next = remove
        ? null
        : await api<Policy>(
            policies,
            {
              warehouse_id: warehouse.id,
              product_id: product.id,
              reorder_point: value,
            },
            undefined,
            'PUT',
          );
      if (remove) await api<void>(path, undefined, undefined, 'DELETE');
      setPolicy(next);
      setPoint(next ? displayDecimal(next.reorder_point) : '');
      setNotice(remove ? 'Reorder point removed.' : 'Reorder point saved.');
    } catch (e) {
      setError(message(e));
      setNeedsReload(true);
    } finally {
      setConfirmRemoval(false);
      setSaving(false);
    }
  }

  if (loading) return <p role="status">{t('Loading reorder point…')}</p>;
  return (
    <>
      {error && <p role="alert">{t(error)}</p>}
      {notice && <p role="status">{t(notice)}</p>}
      {needsReload ? (
        <button
          type="button"
          onClick={() => {
            setLoading(true);
            setError('');
            setNeedsReload(false);
            setAttempt((value) => value + 1);
          }}
        >
          {t('Reload reorder point')}
        </button>
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!inactive && !confirmRemoval) void change(false);
          }}
        >
          <p>
            {policy
              ? t('Current reorder point: {0}', currentPoint)
              : t('No reorder point is set for this pair.')}
          </p>
          {inactive && <p>{t('Choose an active warehouse and product to set a reorder point.')}</p>}
          <fieldset disabled={saving} aria-label={t('Reorder point actions')}>
            {!inactive && (
              <>
                <label>
                  {t('Reorder point')}
                  {product.unit_of_measure ? ` (${product.unit_of_measure})` : ''}
                  <input
                    value={point}
                    onChange={(event) => setPoint(event.target.value)}
                    disabled={confirmRemoval}
                  />
                </label>
                <button
                  className="primary"
                  disabled={confirmRemoval || !point.trim() || point.trim() === currentPoint}
                >
                  {t('Save reorder point')}
                </button>
              </>
            )}
            {policy &&
              (confirmRemoval ? (
                <>
                  <p>{t('Remove the reorder point for this warehouse and product?')}</p>
                  <button type="button" onClick={() => void change(true)}>
                    {t('Confirm removal')}
                  </button>
                  <button type="button" onClick={() => setConfirmRemoval(false)}>
                    {t('Keep reorder point')}
                  </button>
                </>
              ) : (
                <button type="button" onClick={() => setConfirmRemoval(true)}>
                  {t('Remove reorder point')}
                </button>
              ))}
          </fieldset>
        </form>
      )}
    </>
  );
}
