import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import type { DataRow } from './api';
import { customerCollections } from './features';

export function InlineCustomer({
  onCreated,
  onBusy,
}: {
  onCreated: (row: DataRow) => void;
  onBusy: (busy: boolean) => void;
}) {
  const { t } = useLanguage();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [kind, setKind] = useState('organization');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function create() {
    if (!name.trim() || busy) return;
    setBusy(true);
    onBusy(true);
    setError('');
    try {
      const row = await api<DataRow>('/foundation/parties', {
        name: name.trim(),
        party_kind: kind,
      });
      onCreated(row);
      setOpen(false);
      setName('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not create customer');
    } finally {
      setBusy(false);
      onBusy(false);
    }
  }
  return (
    <div className="inline-customer">
      <button
        type="button"
        className="text-button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
      >
        {open ? t('Use an existing customer') : t('+ Add a person or organization')}
      </button>
      {open && (
        <fieldset className="workflow-controls" disabled={busy}>
          <label>
            {t('New customer name')}
            <input
              value={name}
              maxLength={300}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') e.preventDefault();
              }}
            />
          </label>
          <label>
            {t('Type')}
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="organization">{t('Organization')}</option>
              <option value="person">{t('Person')}</option>
            </select>
          </label>
          {error && (
            <p className="form-error" role="alert">
              {t(error)}
            </p>
          )}
          <small>
            {t('This saves the customer to your workspace, even if you cancel the current form.')}
          </small>
          <button
            type="button"
            className="secondary"
            disabled={!name.trim() || busy}
            onClick={() => void create()}
          >
            {busy ? t('Creating…') : t('Create and select')}
          </button>
        </fieldset>
      )}
    </div>
  );
}

type Related = {
  title: string;
  path: string;
  rows: DataRow[];
  more: boolean;
  busy: boolean;
  error: string;
};
export function CustomerWorkspace({
  customer,
  modules,
  permissions,
  onOpen,
}: {
  customer: DataRow;
  modules: string[];
  permissions: string[];
  onOpen: (section: string, row: DataRow) => void;
}) {
  const { t } = useLanguage();
  const [points, setPoints] = useState<DataRow[]>([]);
  const [related, setRelated] = useState<Related[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const base = `/foundation/parties/${customer.id}/contact-points`;
  const collections = customerCollections(modules, permissions, String(customer.id));
  const signature = JSON.stringify(collections);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    setPoints([]);
    setRelated([]);
    const sources: { title: string; path: string }[] = JSON.parse(signature);
    Promise.allSettled([
      api<DataRow[]>(base),
      ...sources.map((source) => api<DataRow[]>(`${source.path}&limit=25&offset=0`)),
    ])
      .then((results) => {
        if (!active) return;
        const contact = results[0];
        if (contact.status === 'fulfilled') setPoints(contact.value);
        else
          setError(
            contact.reason instanceof Error
              ? contact.reason.message
              : 'Could not load contact details',
          );
        setRelated(
          sources.map((source, index) => {
            const result = results[index + 1];
            return {
              ...source,
              rows: result.status === 'fulfilled' ? result.value : [],
              more: result.status === 'fulfilled' && result.value.length === 25,
              busy: false,
              error: result.status === 'rejected' ? 'Could not load this section. Try again.' : '',
            };
          }),
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [base, signature]);
  async function loadMore(source: Related) {
    setRelated((all) =>
      all.map((s) => (s.path === source.path ? { ...s, busy: true, error: '' } : s)),
    );
    try {
      const rows = await api<DataRow[]>(`${source.path}&limit=25&offset=${source.rows.length}`);
      setRelated((all) =>
        all.map((s) =>
          s.path === source.path
            ? { ...s, rows: [...s.rows, ...rows], more: rows.length === 25, busy: false }
            : s,
        ),
      );
    } catch (e) {
      setRelated((all) =>
        all.map((s) =>
          s.path === source.path
            ? {
                ...s,
                busy: false,
                error: e instanceof Error ? e.message : 'Could not load records',
              }
            : s,
        ),
      );
    }
  }
  async function addPoint(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const saved = await api<DataRow>(base, values);
      setPoints((old) => [...old, saved]);
      form.reset();
      setNotice('Contact detail saved.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save contact detail');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="customer-workspace">
      <p className="muted">
        {customer.party_kind === 'person' ? t('Person') : t('Organization')} ·{' '}
        {customer.deactivated ? t('Inactive') : t('Active')}
      </p>
      <h3>{t('Contact details')}</h3>
      {loading && <p role="status">{t('Loading customer information…')}</p>}
      {error && (
        <p role="alert" className="form-error">
          {t(error)}
        </p>
      )}
      {notice && <p role="status">{t(notice)}</p>}
      <dl className="details">
        {points
          .filter((p) => !p.deactivated)
          .map((p) => (
            <div key={String(p.id)}>
              <dt>{t(String(p.kind))}</dt>
              <dd>{String(p.value)}</dd>
            </div>
          ))}
      </dl>
      {!loading && !error && !points.some((p) => !p.deactivated) && (
        <p className="muted">{t('No email, phone or website recorded yet.')}</p>
      )}
      {!customer.deactivated && permissions.includes('corebase.foundation.parties.manage') && (
        <details>
          <summary>{t('Add contact detail')}</summary>
          <form onSubmit={(e) => void addPoint(e)}>
            <fieldset className="workflow-controls" disabled={busy || loading}>
              <label>
                {t('Type')}
                <select name="kind">
                  <option value="email">
                    <Localized text={'Email'} />
                  </option>
                  <option value="phone">{t('Phone')}</option>
                  <option value="web">{t('Website')}</option>
                  <option value="other">{t('Other')}</option>
                </select>
              </label>
              <label>
                {t('Value')}
                <input name="value" required maxLength={320} />
              </label>
              <button className="primary">{busy ? t('Saving…') : t('Save contact detail')}</button>
            </fieldset>
          </form>
        </details>
      )}
      {related.map((source) => (
        <section className="customer-related" key={source.path}>
          <h3>{t(source.title)}</h3>
          {source.error && (
            <p role="alert" className="form-error">
              {t(source.error)}
            </p>
          )}
          <div className="work-list">
            {source.rows.map((row) => (
              <button
                className="work-item"
                key={String(row.id)}
                onClick={() => onOpen(source.title, row)}
              >
                <span>{String(row.title ?? row.display_name)}</span>
                <span className="muted">
                  {t(
                    String(row.status ?? (row.deactivated ? 'Inactive' : 'Active')).replaceAll(
                      '_',
                      ' ',
                    ),
                  )}
                </span>
              </button>
            ))}
          </div>
          {!source.rows.length && !source.error && (
            <p className="muted">{t('No related records yet.')}</p>
          )}
          <p className="muted">
            {source.rows.length}
            {' ' + t('loaded records')}
          </p>
          {(source.more || source.error) && (
            <button
              className="secondary"
              disabled={source.busy}
              onClick={() => void loadMore(source)}
            >
              {source.busy ? t('Loading…') : source.error ? t('Try again') : t('Load more')}
            </button>
          )}
        </section>
      ))}
    </div>
  );
}
