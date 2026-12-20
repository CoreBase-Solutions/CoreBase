import { IconPlus, IconSearch } from '@tabler/icons-react';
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
  Pagination,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 20;

export function CustomersPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('core.party.write');

  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [error, setError] = useState('');

  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [taxId, setTaxId] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');

  const listQ = useQuery({
    queryKey: ['crm', 'customers', search, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/parties', {
        params: {
          query: {
            is_customer: true,
            search: search.trim() || undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const createCustomer = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/parties', {
        body: {
          party_type: 'organization',
          name: name.trim(),
          code: code.trim() || null,
          tax_id: taxId.trim() || null,
          email: email.trim() || null,
          phone: phone.trim() || null,
          is_customer: true,
          is_vendor: false,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['crm', 'customers'] });
      qc.invalidateQueries({ queryKey: ['parties'] });
      setModalOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const items = listQ.data?.items ?? [];
  const total = listQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle="CRM"
        title={t('Customers')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setName('');
                setCode('');
                setTaxId('');
                setEmail('');
                setPhone('');
                setModalOpen(true);
              }}
            >
              <IconPlus size={16} />
              {t('New Customer')}
            </Button>
          )
        }
      />

      <Card>
        <div className="px-5 py-3.5 border-b border-border flex justify-end">
          <div className="relative w-full sm:w-64">
            <IconSearch
              size={15}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-subtle"
            />
            <Input
              className="pl-8 h-8 text-xs"
              placeholder={`${t('Search')}…`}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
            />
          </div>
        </div>

        {listQ.isError && (
          <QueryError
            error={listQ.error}
            onRetry={() => void listQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !listQ.isLoading && !listQ.isError ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Name')}</th>
                  <th className="px-4 py-2.5">{t('Tax ID')}</th>
                  <th className="px-4 py-2.5">{t('Email')}</th>
                  <th className="px-4 py-2.5">{t('Phone')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((c) => (
                  <tr key={c.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium text-ink">
                      {c.name}
                      {c.code && <span className="ml-2 text-xs text-ink-muted font-mono">{c.code}</span>}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-muted">{c.tax_id ?? '—'}</td>
                    <td className="px-4 py-3 text-ink-muted">{c.email ?? '—'}</td>
                    <td className="px-4 py-3 text-ink-muted tabular-nums">{c.phone ?? '—'}</td>
                    <td className="px-4 py-3">
                      <Badge tone={c.is_active ? 'success' : 'neutral'}>
                        {c.is_active ? t('Active') : t('Inactive')}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <Pagination
          total={total}
          limit={PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
          prevLabel={t('Previous')}
          nextLabel={t('Next')}
        />
      </Card>

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={t('New Customer')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createCustomer.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Name')} required>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Code')}>
              <Input value={code} onChange={(e) => setCode(e.target.value)} />
            </Field>
            <Field label={t('Tax ID')}>
              <Input placeholder="10-digit VÖEN" value={taxId} onChange={(e) => setTaxId(e.target.value)} />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Email')}>
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label={t('Phone')}>
              <Input placeholder="+994 ..." value={phone} onChange={(e) => setPhone(e.target.value)} />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createCustomer.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
