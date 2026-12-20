import { IconPlus } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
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
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

const PAGE_SIZE = 25;

export function ActivitiesPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('crm.deal.write');

  const [offset, setOffset] = useState(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [error, setError] = useState('');

  const [partyId, setPartyId] = useState('');
  const [kind, setKind] = useState<'note' | 'call' | 'meeting' | 'email'>('call');
  const [summary, setSummary] = useState('');
  const [body, setBody] = useState('');

  const listQ = useQuery({
    queryKey: ['crm', 'activities', offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/crm/activities', {
        params: { query: { limit: PAGE_SIZE, offset } },
      });
      if (err) throw err;
      return data;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));

  const createAct = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/crm/activities', {
        body: {
          party_id: partyId,
          kind,
          summary: summary.trim(),
          body: body.trim() || null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['crm', 'activities'] });
      setModalOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const parties = partiesQ.data ?? [];
  const partyNames = new Map(parties.map((p) => [p.id, p.name]));
  const items = listQ.data?.items ?? [];
  const total = listQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle="CRM"
        title={t('Activities')}
        actions={
          canWrite && (
            <Button
              variant="primary"
              onClick={() => {
                setError('');
                setPartyId(parties[0]?.id ?? '');
                setKind('call');
                setSummary('');
                setBody('');
                setModalOpen(true);
              }}
            >
              <IconPlus size={16} />
              Log Activity
            </Button>
          )
        }
      />

      <Card>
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
          <div className="divide-y divide-border">
            {items.map((a) => (
              <div key={a.id} className="px-5 py-3.5 flex items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <Badge tone="primary">{a.kind}</Badge>
                    <span className="text-sm font-medium text-ink">{a.summary}</span>
                  </div>
                  {a.body && <p className="text-xs text-ink-muted">{a.body}</p>}
                  <div className="text-xs text-ink-subtle">
                    {partyNames.get(a.party_id) ?? a.party_id.slice(0, 8)}
                  </div>
                </div>
                <span className="text-xs text-ink-subtle tabular-nums shrink-0">
                  {a.created_at.slice(0, 16).replace('T', ' ')}
                </span>
              </div>
            ))}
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="Log CRM Activity">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createAct.mutate();
          }}
          className="space-y-3.5"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Customers')} required>
            <Select required value={partyId} onChange={(e) => setPartyId(e.target.value)}>
              {parties.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t('Type')}>
            <Select
              value={kind}
              onChange={(e) => setKind(e.target.value as 'note' | 'call' | 'meeting' | 'email')}
            >
              <option value="call">Call</option>
              <option value="meeting">Meeting</option>
              <option value="email">Email</option>
              <option value="note">Note</option>
            </Select>
          </Field>
          <Field label="Summary" required>
            <Input required value={summary} onChange={(e) => setSummary(e.target.value)} />
          </Field>
          <Field label="Details">
            <Input value={body} onChange={(e) => setBody(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createAct.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
