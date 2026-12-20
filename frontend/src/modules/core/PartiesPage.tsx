import { IconBriefcase, IconFileInvoice, IconPencil, IconPlus, IconSearch } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { DocumentChatter } from '../../components/DocumentChatter';
import { SmartButton } from '../../components/StatusBar';
import { formatMoney, sumByCurrency, toFixedDecimal } from '../../components/money';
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
import { useDebouncedValue } from '../../components/useDebouncedValue';
import { useT } from '../../i18n';

type PartyOut = components['schemas']['PartyOut'];

const PAGE_SIZE = 20;

export function PartiesPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('core.party.write');

  const [search, setSearch] = useState('');
  const debouncedSearch = useDebouncedValue(search, 300);
  const [roleFilter, setRoleFilter] = useState<'all' | 'customer' | 'vendor'>('all');
  const [offset, setOffset] = useState(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<PartyOut | null>(null);
  const [profileParty, setProfileParty] = useState<PartyOut | null>(null);
  const [formError, setFormError] = useState('');

  const [partyType, setPartyType] = useState<'organization' | 'person'>('organization');
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [taxId, setTaxId] = useState('');
  const [legalAddress, setLegalAddress] = useState('');
  const [bankName, setBankName] = useState('');
  const [iban, setIban] = useState('');
  const [swift, setSwift] = useState('');
  const [privateNote, setPrivateNote] = useState('');
  const [isCustomer, setIsCustomer] = useState(true);
  const [isVendor, setIsVendor] = useState(false);

  const listQ = useQuery({
    queryKey: ['parties', debouncedSearch, roleFilter, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/parties', {
        params: {
          query: {
            search: debouncedSearch.trim() || undefined,
            is_customer: roleFilter === 'customer' ? true : undefined,
            is_vendor: roleFilter === 'vendor' ? true : undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const partyDealsQ = useQuery({
    queryKey: ['crm', 'deals', 'party', profileParty?.id],
    enabled: Boolean(profileParty && permissions.includes('crm.deal.read')),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/crm/deals', {
        params: { query: { party_id: profileParty!.id, limit: 50 } },
      });
      if (error) throw error;
      return data;
    },
  });

  const partyInvoicesQ = useQuery({
    queryKey: ['invoicing', 'invoices', 'party', profileParty?.id],
    enabled: Boolean(profileParty && permissions.includes('invoicing.invoice.read')),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/invoicing/invoices', {
        params: { query: { party_id: profileParty!.id, limit: 50 } },
      });
      if (error) throw error;
      return data;
    },
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (editing) {
        const { data, error } = await api.PATCH('/api/v1/parties/{party_id}', {
          params: { path: { party_id: editing.id } },
          body: {
            version: editing.version,
            name: name.trim(),
            code: code.trim() || null,
            email: email.trim() || null,
            phone: phone.trim() || null,
            tax_id: taxId.trim() || null,
            legal_address: legalAddress.trim() || null,
            bank_name: bankName.trim() || null,
            iban: iban.trim() || null,
            swift: swift.trim() || null,
            private_note: privateNote.trim() || null,
            is_customer: isCustomer,
            is_vendor: isVendor,
          },
        });
        if (error) throw error;
        return data;
      }
      const { data, error } = await api.POST('/api/v1/parties', {
        body: {
          party_type: partyType,
          name: name.trim(),
          code: code.trim() || null,
          email: email.trim() || null,
          phone: phone.trim() || null,
          tax_id: taxId.trim() || null,
          legal_address: legalAddress.trim() || null,
          bank_name: bankName.trim() || null,
          iban: iban.trim() || null,
          swift: swift.trim() || null,
          private_note: privateNote.trim() || null,
          is_customer: isCustomer,
          is_vendor: isVendor,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['parties'] });
      setModalOpen(false);
      setEditing(null);
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  function openCreate() {
    setEditing(null);
    setFormError('');
    setPartyType('organization');
    setName('');
    setCode('');
    setEmail('');
    setPhone('');
    setTaxId('');
    setLegalAddress('');
    setBankName('');
    setIban('');
    setSwift('');
    setPrivateNote('');
    setIsCustomer(true);
    setIsVendor(false);
    setModalOpen(true);
  }

  function openEdit(party: PartyOut) {
    setEditing(party);
    setFormError('');
    setPartyType(party.party_type === 'person' ? 'person' : 'organization');
    setName(party.name);
    setCode(party.code ?? '');
    setEmail(party.email ?? '');
    setPhone(party.phone ?? '');
    setTaxId(party.tax_id ?? '');
    setLegalAddress(party.legal_address ?? '');
    setBankName(party.bank_name ?? '');
    setIban(party.iban ?? '');
    setSwift(party.swift ?? '');
    setPrivateNote(party.private_note ?? '');
    setIsCustomer(party.is_customer);
    setIsVendor(party.is_vendor);
    setModalOpen(true);
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError('');
    saveMutation.mutate();
  }

  const items = listQ.data?.items ?? [];
  const total = listQ.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Workspace')}
        title={t('Parties')}
        actions={
          canWrite && (
            <Button variant="primary" onClick={openCreate}>
              <IconPlus size={16} />
              {t('New Party')}
            </Button>
          )
        }
      />

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-border">
          <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
            {(['all', 'customer', 'vendor'] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setRoleFilter(key);
                  setOffset(0);
                }}
                className={`px-3 h-8 font-medium cursor-pointer ${
                  roleFilter === key
                    ? 'bg-primary-soft text-primary'
                    : 'bg-surface text-ink-muted hover:text-ink'
                }`}
              >
                {key === 'all' ? t('All') : key === 'customer' ? t('Customers') : t('Vendors')}
              </button>
            ))}
          </div>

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
                  <th className="px-4 py-2.5">{t('Code')}</th>
                  <th className="px-4 py-2.5">{t('Type')}</th>
                  <th className="px-4 py-2.5">{t('Role')}</th>
                  <th className="px-4 py-2.5">{t('Email')}</th>
                  <th className="px-4 py-2.5">{t('Tax ID')}</th>
                  {canWrite && <th className="px-4 py-2.5 text-right">{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {items.map((p) => (
                  <tr key={p.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3 font-medium">
                      <button
                        type="button"
                        onClick={() => setProfileParty(p)}
                        className="text-left text-primary hover:underline cursor-pointer"
                      >
                        {p.name}
                      </button>
                    </td>
                    <td className="px-4 py-3 text-ink-muted tabular-nums">{p.code ?? '—'}</td>
                    <td className="px-4 py-3 text-ink-muted">
                      {p.party_type === 'person' ? t('Person') : t('Organization')}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {p.is_customer && <Badge tone="primary">{t('Customers')}</Badge>}
                        {p.is_vendor && <Badge tone="warning">{t('Vendors')}</Badge>}
                        {!p.is_customer && !p.is_vendor && <Badge>—</Badge>}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-ink-muted">{p.email ?? '—'}</td>
                    <td className="px-4 py-3 text-ink-muted tabular-nums">{p.tax_id ?? '—'}</td>
                    {canWrite && (
                      <td className="px-4 py-3 text-right">
                        <Button size="sm" variant="ghost" onClick={() => openEdit(p)}>
                          <IconPencil size={14} />
                          {t('Edit')}
                        </Button>
                      </td>
                    )}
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

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? t('Edit Party') : t('New Party')}
      >
        <form onSubmit={handleSubmit} className="space-y-3.5">
          {formError && <Alert>{formError}</Alert>}

          {!editing && (
            <Field label={t('Type')}>
              <Select
                value={partyType}
                onChange={(e) => setPartyType(e.target.value as 'organization' | 'person')}
              >
                <option value="organization">{t('Organization')}</option>
                <option value="person">{t('Person')}</option>
              </Select>
            </Field>
          )}

          <Field label={t('Name')} required>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Code')}>
              <Input value={code} onChange={(e) => setCode(e.target.value)} />
            </Field>
            <Field label={t('Tax ID')}>
              <Input value={taxId} onChange={(e) => setTaxId(e.target.value)} />
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Email')}>
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label={t('Phone')}>
              <Input value={phone} onChange={(e) => setPhone(e.target.value)} />
            </Field>
          </div>

          <Field label={t('Legal Address')}>
            <Input value={legalAddress} onChange={(e) => setLegalAddress(e.target.value)} />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Bank')}>
              <Input value={bankName} onChange={(e) => setBankName(e.target.value)} />
            </Field>
            <Field label="SWIFT / BIC">
              <Input value={swift} onChange={(e) => setSwift(e.target.value)} />
            </Field>
          </div>

          <Field label="IBAN">
            <Input
              className="font-mono"
              value={iban}
              onChange={(e) => setIban(e.target.value)}
            />
          </Field>

          <Field label={t('Internal Note')}>
            <Input
              placeholder="Internal only — never printed on invoices or delivery acts"
              value={privateNote}
              onChange={(e) => setPrivateNote(e.target.value)}
            />
          </Field>

          <div className="flex items-center gap-5 pt-1">
            <label className="inline-flex items-center gap-2 text-sm text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={isCustomer}
                onChange={(e) => setIsCustomer(e.target.checked)}
              />
              {t('Customers')}
            </label>
            <label className="inline-flex items-center gap-2 text-sm text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={isVendor}
                onChange={(e) => setIsVendor(e.target.checked)}
              />
              {t('Vendors')}
            </label>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={saveMutation.isPending}>
              {editing ? t('Save') : t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={profileParty !== null}
        onClose={() => setProfileParty(null)}
        title={profileParty?.name ?? ''}
        size="lg"
      >
        {profileParty && (() => {
          const dealsTotal = partyDealsQ.data?.total ?? 0;
          const invItems = partyInvoicesQ.data?.items ?? [];
          const invTotal = partyInvoicesQ.data?.total ?? 0;
          const openInvoices = invItems.filter(
            (i) => i.status === 'issued' || i.status === 'partially_paid',
          );
          const openByCurrency = sumByCurrency(
            openInvoices,
            (i) => i.amount_due,
            (i) => i.currency,
          );
          return (
            <div className="space-y-4 text-sm">
              {partyDealsQ.isError && (
                <QueryError
                  error={partyDealsQ.error}
                  onRetry={() => void partyDealsQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}
              {partyInvoicesQ.isError && (
                <QueryError
                  error={partyInvoicesQ.error}
                  onRetry={() => void partyInvoicesQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
                <div className="flex flex-wrap gap-1.5">
                  {profileParty.is_customer && <Badge tone="primary">{t('Customers')}</Badge>}
                  {profileParty.is_vendor && <Badge tone="warning">{t('Vendors')}</Badge>}
                  {profileParty.tax_id && <Badge>VÖEN: {profileParty.tax_id}</Badge>}
                </div>
                <div className="flex flex-wrap gap-2">
                  {permissions.includes('crm.deal.read') && (
                    <SmartButton
                      icon={<IconBriefcase size={16} />}
                      value={dealsTotal}
                      label={t('Deals')}
                    />
                  )}
                  {permissions.includes('invoicing.invoice.read') && (
                    <SmartButton
                      icon={<IconFileInvoice size={16} />}
                      value={
                        openByCurrency.length === 0 ? (
                          `${invTotal} · 0.00`
                        ) : openByCurrency.length === 1 ? (
                          `${invTotal} · ${formatMoney(toFixedDecimal(openByCurrency[0].total, 2), openByCurrency[0].currency)}`
                        ) : (
                          <span className="flex flex-wrap items-center gap-1">
                            <span>{invTotal}</span>
                            {openByCurrency.map((entry) => (
                              <Badge key={entry.currency} tone="primary">
                                {formatMoney(toFixedDecimal(entry.total, 2), entry.currency)}
                              </Badge>
                            ))}
                          </span>
                        )
                      }
                      label={t('Open Balance')}
                    />
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs text-ink-muted">
                <div>
                  <div className="text-ink-subtle">{t('Email')} / {t('Phone')}</div>
                  <div className="text-ink mt-0.5">
                    {[profileParty.email, profileParty.phone].filter(Boolean).join(' · ') || '—'}
                  </div>
                </div>
                <div>
                  <div className="text-ink-subtle">{t('Legal Address')}</div>
                  <div className="text-ink mt-0.5">{profileParty.legal_address || '—'}</div>
                </div>
                <div>
                  <div className="text-ink-subtle">{t('Bank')} / SWIFT</div>
                  <div className="text-ink mt-0.5">
                    {[profileParty.bank_name, profileParty.swift].filter(Boolean).join(' · ') || '—'}
                  </div>
                </div>
                <div>
                  <div className="text-ink-subtle">IBAN</div>
                  <div className="text-ink font-mono mt-0.5">{profileParty.iban || '—'}</div>
                </div>
              </div>

              {profileParty.private_note && (
                <div className="rounded-md border border-warning/30 bg-warning-soft/40 px-3 py-2 text-xs text-ink">
                  <strong className="text-warning">{t('Internal Note')}:</strong>{' '}
                  {profileParty.private_note}
                </div>
              )}

              <DocumentChatter
                resourceType="party"
                resourceId={profileParty.id}
                permissions={permissions}
                canWrite={canWrite}
              />
            </div>
          );
        })()}
      </Modal>
    </div>
  );
}
