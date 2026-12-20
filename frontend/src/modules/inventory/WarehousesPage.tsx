import { IconPlus } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

export function WarehousesPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('inventory.stock.write');

  const [modalOpen, setModalOpen] = useState(false);
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [error, setError] = useState('');

  const warehousesQ = useQuery({
    queryKey: ['inventory', 'warehouses'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/inventory/warehouses');
      if (err) throw err;
      return data;
    },
  });

  const createWh = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a legal company first.');
      const { data, error: err } = await api.POST('/api/v1/inventory/warehouses', {
        body: { company_id: activeCompanyId, code: code.trim(), name: name.trim() },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inventory', 'warehouses'] });
      setModalOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const items = warehousesQ.data ?? [];

  return (
    <div>
      <PageHeader
        pretitle={t('Inventory')}
        title={t('Warehouses')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setCode('');
                setName('');
                setModalOpen(true);
              }}
            >
              <IconPlus size={16} />
              New Warehouse
            </Button>
          )
        }
      />

      <Card>
        {warehousesQ.isError && (
          <QueryError
            error={warehousesQ.error}
            onRetry={() => void warehousesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {items.length === 0 && !warehousesQ.isLoading && !warehousesQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="divide-y divide-border">
            {items.map((w) => (
              <div key={w.id} className="px-5 py-3 flex items-center justify-between text-sm">
                <div>
                  <span className="font-medium text-ink">{w.name}</span>
                  <span className="ml-2 font-mono text-xs text-ink-muted">{w.code}</span>
                </div>
                <Badge tone={w.is_active ? 'success' : 'neutral'}>
                  {w.is_active ? t('Active') : t('Inactive')}
                </Badge>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="New Warehouse">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createWh.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Code')} required>
            <Input required placeholder="MAIN" value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          <Field label={t('Name')} required>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createWh.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
