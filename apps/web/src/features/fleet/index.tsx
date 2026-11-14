import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError } from '../../api';
import { Panel, WorkspaceHeader } from '../../components';
import { useLanguage } from '../../language';
import { displayDecimal } from '../../money';
import { TableScroll } from '../../table-scroll';

type Vehicle = {
  id: string;
  name: string;
  plate: string;
  driver: string;
  next_service_on: string | null;
  kilometers: number | null;
  archived_at: string | null;
};
type VehicleState = 'active' | 'archived' | 'all';
type Reading = { id: string; kilometers: number; created_at: string };
type ServiceRecord = {
  id: string;
  vehicle_id: string;
  serviced_on: string;
  description: string;
  notes: string;
  provider: string;
  kilometers: number | null;
  cost: string | null;
  currency: string | null;
  vehicle_name?: string;
  plate?: string;
  archived_at?: string | null;
};
const root = '/fleet/vehicles';
const calendarDate = (date: string, language: string) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString(language, { timeZone: 'UTC' });
const message = (error: unknown) =>
  error instanceof Error ? error.message : 'Could not load Fleet.';

function useRead<T>(path: string) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>();
  const key = `${path}:${revision}`;
  useEffect(() => {
    let active = true;
    api<T>(path)
      .then((data) => {
        if (active) setResult({ key, data });
      })
      .catch((error) => {
        if (active) setResult({ key, error: message(error) });
      });
    return () => {
      active = false;
    };
  }, [key, path]);
  return {
    result: result?.key === key ? result : undefined,
    reload: () => setRevision((n) => n + 1),
  };
}

export default function FleetWorkspace({
  permissions,
  section,
  id,
  navigate,
}: {
  permissions: string[];
  section: string;
  id?: string;
  navigate: (section: string, id?: string) => void;
}) {
  const { t } = useLanguage();
  const [listState, setListState] = useState<VehicleState>('active');
  const canManage = permissions.includes('corebase.fleet.manage');
  const fleetServices = section === 'Services';
  const linkedService = section === 'Service history';
  const open = (id?: string) => navigate('Vehicles', id);
  return (
    <div className="fleet-workspace">
      <WorkspaceHeader title="Fleet" module="fleet">
        <nav className="tabs" aria-label={t('Fleet sections')}>
          {['Vehicles', 'Services'].map((name) => (
            <a
              key={name}
              href={`/app/fleet/${name}`}
              aria-current={
                (fleetServices || linkedService ? 'Services' : 'Vehicles') === name
                  ? 'page'
                  : undefined
              }
              onClick={(event) => {
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                navigate(name);
              }}
            >
              {t(name)}
            </a>
          ))}
        </nav>
      </WorkspaceHeader>
      {!permissions.includes('corebase.fleet.read') ? (
        <p>{t('Your role does not include access to this section.')}</p>
      ) : fleetServices ? (
        <Panel title="Fleet services">
          <ServiceHistory
            endpoint="/fleet/services"
            canManage={false}
            openVehicle={(id) => navigate('Service history', id)}
          />
        </Panel>
      ) : id === 'new' ? (
        canManage ? (
          <Panel title="Add vehicle">
            <VehicleForm onSave={open} onCancel={() => open()} />
          </Panel>
        ) : (
          <p>{t('Your role does not include access to this action.')}</p>
        )
      ) : id ? (
        <VehicleDetail
          key={`${section}:${id}`}
          id={id}
          canManage={canManage}
          initialServices={linkedService}
          back={() => (linkedService ? navigate('Services') : open())}
        />
      ) : (
        <VehicleList
          canManage={canManage}
          open={open}
          state={listState}
          changeState={setListState}
        />
      )}
    </div>
  );
}

function PageButtons({
  offset,
  more,
  change,
}: {
  offset: number;
  more: boolean;
  change: (value: number) => void;
}) {
  const { t } = useLanguage();
  if (!offset && !more) return null;
  return (
    <nav className="pagination" aria-label={t('Pages')}>
      <button type="button" disabled={!offset} onClick={() => change(offset - 25)}>
        {t('Previous page')}
      </button>
      <button type="button" disabled={!more} onClick={() => change(offset + 25)}>
        {t('Next page')}
      </button>
    </nav>
  );
}

function VehicleList({
  canManage,
  open,
  state,
  changeState,
}: {
  canManage: boolean;
  open: (id: string) => void;
  state: VehicleState;
  changeState: (state: VehicleState) => void;
}) {
  const { t, language } = useLanguage();
  const [query, setQuery] = useState('');
  const [serviceBy, setServiceBy] = useState('');
  const [offset, setOffset] = useState(0);
  const params = new URLSearchParams({ q: query, state, limit: '26', offset: String(offset) });
  if (serviceBy) params.set('service_by', serviceBy);
  const { result, reload } = useRead<Vehicle[]>(`${root}?${params}`);
  const vehicles = result?.data ?? [];
  return (
    <Panel title="Vehicles">
      {canManage && (
        <button type="button" className="primary" onClick={() => open('new')}>
          {t('Add vehicle')}
        </button>
      )}
      <form
        className="inline-form"
        onSubmit={(event) => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          setQuery(String(fields.get('q') ?? '').trim());
          setServiceBy(String(fields.get('service_by') ?? ''));
          setOffset(0);
          reload();
        }}
      >
        <label>
          {t('Find by vehicle name, plate or driver')}
          <input name="q" maxLength={120} />
        </label>
        <label>
          {t('Vehicle status')}
          <select
            aria-label={t('Vehicle status')}
            value={state}
            onChange={(event) => {
              changeState(event.target.value as VehicleState);
              setOffset(0);
            }}
          >
            <option value="active">{t('Active')}</option>
            <option value="archived">{t('Archived')}</option>
            <option value="all">{t('All vehicles')}</option>
          </select>
        </label>
        <label>
          {t('Service due by')}
          <input name="service_by" type="date" defaultValue={serviceBy} />
        </label>
        <button className="secondary">{t('Search')}</button>
      </form>
      {!result ? (
        <p role="status">{t('Loading…')}</p>
      ) : result.error ? (
        <p role="alert">
          {t(result.error)} <button onClick={reload}>{t('Try again')}</button>
        </p>
      ) : vehicles.length ? (
        <TableScroll label={t('Vehicles')}>
          <table>
            <thead>
              <tr>
                <th>{t('Name')}</th>
                <th>{t('Registration plate')}</th>
                <th>{t('Driver')}</th>
                <th>{t('Odometer (km)')}</th>
                <th>{t('Next service date')}</th>
              </tr>
            </thead>
            <tbody>
              {vehicles.slice(0, 25).map((row) => (
                <tr key={row.id}>
                  <td>
                    <button type="button" onClick={() => open(row.id)}>
                      {row.name}
                    </button>
                    {row.archived_at && <small className="muted"> · {t('Archived')}</small>}
                  </td>
                  <td>{row.plate}</td>
                  <td>{row.driver || '—'}</td>
                  <td>{row.kilometers?.toLocaleString(language) ?? '—'}</td>
                  <td>{row.next_service_on ? calendarDate(row.next_service_on, language) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : (
        <p>
          {t(
            query || serviceBy || state !== 'active' ? 'No matching records.' : 'No vehicles yet.',
          )}
        </p>
      )}
      {result?.data && (
        <PageButtons offset={offset} more={vehicles.length > 25} change={setOffset} />
      )}
    </Panel>
  );
}

function VehicleForm({
  vehicle,
  onSave,
  onCancel,
}: {
  vehicle?: Vehicle;
  onSave: (id: string) => void;
  onCancel: () => void;
}) {
  const { t } = useLanguage();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving.current) return;
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    const body = { ...fields, next_service_on: fields.next_service_on || null };
    setError('');
    saving.current = true;
    setBusy(true);
    try {
      const saved = vehicle
        ? await api<Vehicle>(
            `${root}/${encodeURIComponent(vehicle.id)}`,
            {
              ...body,
              expected_name: vehicle.name,
              expected_plate: vehicle.plate,
              expected_driver: vehicle.driver,
              expected_next_service_on: vehicle.next_service_on,
            },
            undefined,
            'PATCH',
          )
        : await api<Vehicle>(root, body);
      onSave(saved.id);
    } catch (error) {
      setError(
        error instanceof ApiError && error.status < 500
          ? t(message(error))
          : t(vehicle ? 'Could not confirm the update.' : 'Check Vehicles before trying again.'),
      );
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }
  return (
    <form onSubmit={(event) => void submit(event)}>
      <fieldset disabled={busy}>
        <label>
          {t('Name')}
          <input name="name" required maxLength={120} defaultValue={vehicle?.name} />
        </label>
        <label>
          {t('Registration plate')}
          <input name="plate" required maxLength={32} defaultValue={vehicle?.plate} />
        </label>
        <label>
          {t('Driver (optional)')}
          <input name="driver" maxLength={120} defaultValue={vehicle?.driver} />
        </label>
        <label>
          {t('Next service date')}
          <input name="next_service_on" type="date" defaultValue={vehicle?.next_service_on ?? ''} />
        </label>
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      <button className="primary" disabled={busy}>
        {t('Save')}
      </button>
      <button type="button" disabled={busy} onClick={onCancel}>
        {t(vehicle ? 'Cancel' : 'Back')}
      </button>
    </form>
  );
}

function VehicleDetail({
  id,
  canManage,
  back,
  initialServices,
}: {
  id: string;
  canManage: boolean;
  back: () => void;
  initialServices: boolean;
}) {
  const { t, language } = useLanguage();
  const path = `${root}/${encodeURIComponent(id)}`;
  const [showServices, setShowServices] = useState(initialServices);
  const [editing, setEditing] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [archiveError, setArchiveError] = useState('');
  const vehicle = useRead<Vehicle>(path);
  const current = vehicle.result?.data;
  function closeEdit() {
    setEditing(false);
    vehicle.reload();
  }
  async function setArchived(archived: boolean) {
    if (archiving) return;
    setArchiving(true);
    setArchiveError('');
    try {
      await api(`${path}/archive`, { archived }, undefined, 'PATCH');
      setConfirmArchive(false);
    } catch (error) {
      setArchiveError(message(error));
    } finally {
      setArchiving(false);
      vehicle.reload();
    }
  }
  return (
    <Panel title={showServices ? 'Service history' : 'Odometer history'}>
      <button type="button" onClick={back}>
        {t(initialServices ? 'Back to fleet services' : 'Back to vehicles')}
      </button>
      {!vehicle.result ? (
        <p role="status">{t('Loading…')}</p>
      ) : vehicle.result.error ? (
        <p role="alert">
          {t(vehicle.result.error)} <button onClick={vehicle.reload}>{t('Try again')}</button>
        </p>
      ) : (
        current && (
          <>
            <h3>{current.name}</h3>
            <p>
              {current.plate} · {t('Odometer (km)')}{' '}
              {current.kilometers?.toLocaleString(language) ?? '—'}
            </p>
            {current.driver && (
              <p>
                {t('Driver')} · {current.driver}
              </p>
            )}
            {current.next_service_on && (
              <p>
                {t('Next service date')} · {calendarDate(current.next_service_on, language)}
              </p>
            )}
            {current.archived_at && <p>{t('Archived vehicle. Restore it to add new records.')}</p>}
            {archiveError && <p role="alert">{t(archiveError)}</p>}
            {canManage &&
              (editing ? (
                <VehicleForm vehicle={current} onSave={closeEdit} onCancel={closeEdit} />
              ) : current.archived_at ? (
                <button type="button" disabled={archiving} onClick={() => void setArchived(false)}>
                  {t('Restore vehicle')}
                </button>
              ) : confirmArchive ? (
                <div className="quick-actions">
                  <p>{t('Archive this vehicle and keep its history?')}</p>
                  <button type="button" disabled={archiving} onClick={() => void setArchived(true)}>
                    {t('Confirm archive')}
                  </button>
                  <button
                    type="button"
                    disabled={archiving}
                    onClick={() => setConfirmArchive(false)}
                  >
                    {t('Cancel')}
                  </button>
                </div>
              ) : (
                <div className="quick-actions">
                  <button type="button" onClick={() => setEditing(true)}>
                    {t('Edit vehicle')}
                  </button>
                  <button type="button" onClick={() => setConfirmArchive(true)}>
                    {t('Archive vehicle')}
                  </button>
                </div>
              ))}
            <div className="quick-actions" role="group" aria-label={t('Vehicle history')}>
              <button
                type="button"
                aria-pressed={!showServices}
                onClick={() => setShowServices(false)}
              >
                {t('Odometer')}
              </button>
              <button
                type="button"
                aria-pressed={showServices}
                onClick={() => setShowServices(true)}
              >
                {t('Services')}
              </button>
            </div>
            {showServices ? (
              <ServiceHistory
                endpoint={`${path}/services`}
                canManage={canManage && !current.archived_at}
              />
            ) : (
              <OdometerHistory
                path={path}
                canManage={canManage && !current.archived_at}
                refreshVehicle={vehicle.reload}
              />
            )}
          </>
        )
      )}
    </Panel>
  );
}

function OdometerHistory({
  path,
  canManage,
  refreshVehicle,
}: {
  path: string;
  canManage: boolean;
  refreshVehicle: () => void;
}) {
  const { t, language } = useLanguage();
  const [offset, setOffset] = useState(0);
  const history = useRead<Reading[]>(`${path}/odometer?limit=26&offset=${offset}`);
  const readings = history.result?.data ?? [];
  return (
    <>
      {canManage && (
        <ReadingForm
          path={path}
          onSaved={() => {
            setOffset(0);
            history.reload();
            refreshVehicle();
          }}
        />
      )}
      {!history.result ? (
        <p role="status">{t('Loading…')}</p>
      ) : history.result.error ? (
        <p role="alert">
          {t(history.result.error)} <button onClick={history.reload}>{t('Try again')}</button>
        </p>
      ) : readings.length ? (
        <TableScroll label={t('Odometer history')}>
          <table>
            <thead>
              <tr>
                <th>{t('Date')}</th>
                <th>{t('Odometer (km)')}</th>
              </tr>
            </thead>
            <tbody>
              {readings.slice(0, 25).map((row) => (
                <tr key={row.id}>
                  <td>{new Date(row.created_at).toLocaleString(language)}</td>
                  <td>{row.kilometers.toLocaleString(language)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : (
        <p>{t('No odometer readings yet.')}</p>
      )}
      {history.result?.data && (
        <PageButtons offset={offset} more={readings.length > 25} change={setOffset} />
      )}
    </>
  );
}

function ServiceHistory({
  endpoint,
  canManage,
  openVehicle,
}: {
  endpoint: string;
  canManage: boolean;
  openVehicle?: (id: string) => void;
}) {
  const { t, language } = useLanguage();
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [filters, setFilters] = useState({ q: '', from: '', to: '' });
  const [dateError, setDateError] = useState(false);
  const filterForm = useRef<HTMLFormElement>(null);
  const params = new URLSearchParams({ limit: '26', offset: String(offset) });
  if (filters.q) params.set('q', filters.q);
  if (filters.from) params.set('date_from', filters.from);
  if (filters.to) params.set('date_to', filters.to);
  const { result, reload } = useRead<ServiceRecord[]>(`${endpoint}?${params}`);
  const rows = result?.data ?? [];
  const filtered = Boolean(filters.q || filters.from || filters.to);
  return (
    <>
      {canManage &&
        (adding ? (
          <ServiceForm
            endpoint={endpoint}
            close={() => setAdding(false)}
            onSaved={() => {
              setAdding(false);
              setOffset(0);
              filterForm.current?.reset();
              reload();
            }}
          />
        ) : (
          <button type="button" className="primary" onClick={() => setAdding(true)}>
            {t('Log service')}
          </button>
        ))}
      <form
        ref={filterForm}
        className="inline-form"
        onSubmit={(event) => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          const from = String(fields.get('from') ?? '');
          const to = String(fields.get('to') ?? '');
          if (from && to && from > to) {
            setDateError(true);
            return;
          }
          setDateError(false);
          setFilters({ q: String(fields.get('q') ?? '').trim(), from, to });
          setOffset(0);
        }}
        onReset={() => {
          setDateError(false);
          setFilters({ q: '', from: '', to: '' });
          setOffset(0);
        }}
      >
        <label>
          {t('Search services')}
          <input name="q" maxLength={160} />
        </label>
        <label>
          {t('From date')}
          <input name="from" type="date" max="9999-12-31" />
        </label>
        <label>
          {t('To date')}
          <input name="to" type="date" max="9999-12-31" />
        </label>
        <button type="submit" className="secondary">
          {t('Search')}
        </button>
        {(filtered || dateError) && (
          <button type="reset" className="text-button">
            {t('Clear filters')}
          </button>
        )}
      </form>
      {dateError && <p role="alert">{t('The start date must be on or before the end date.')}</p>}
      {!result ? (
        <p role="status">{t('Loading…')}</p>
      ) : result.error ? (
        <p role="alert">
          {t(result.error)} <button onClick={reload}>{t('Try again')}</button>
        </p>
      ) : rows.length ? (
        <TableScroll label={t('Service history')}>
          <table>
            <thead>
              <tr>
                <th>{t('Service date')}</th>
                {openVehicle && <th>{t('Vehicle')}</th>}
                <th>{t('Work performed')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 25).map((row) => (
                <tr key={row.id}>
                  <td>
                    {new Date(`${row.serviced_on}T00:00:00Z`).toLocaleDateString(language, {
                      timeZone: 'UTC',
                    })}
                  </td>
                  {openVehicle && (
                    <td>
                      <button type="button" onClick={() => openVehicle(row.vehicle_id)}>
                        {row.vehicle_name}
                      </button>
                      <small className="muted">
                        {' '}
                        {row.plate}
                        {row.archived_at ? ` · ${t('Archived')}` : ''}
                      </small>
                    </td>
                  )}
                  <td>
                    <strong>{row.description}</strong>
                    {row.provider && (
                      <div className="muted">
                        {t('Service provider')} · {row.provider}
                      </div>
                    )}
                    {typeof row.cost === 'string' && row.currency && (
                      <span className="muted">
                        {t('Service cost')} · {displayDecimal(row.cost, 2, language)} {row.currency}
                      </span>
                    )}
                    {typeof row.kilometers === 'number' && (
                      <div className="muted">
                        {t('Mileage at service (km)')} · {row.kilometers.toLocaleString(language)}
                      </div>
                    )}
                    {row.notes && <div className="muted">{row.notes}</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : (
        <p>{t(filtered ? 'No services match these filters.' : 'No services logged yet.')}</p>
      )}
      {result?.data && <PageButtons offset={offset} more={rows.length > 25} change={setOffset} />}
    </>
  );
}

function ServiceForm({
  endpoint,
  close,
  onSaved,
}: {
  endpoint: string;
  close: () => void;
  onSaved: () => void;
}) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const saving = useRef(false);
  const pending = useRef<
    | {
        key: string;
        body: Record<string, FormDataEntryValue | number | null>;
      }
    | undefined
  >(undefined);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving.current) return;
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    if (!pending.current) {
      const cost = String(fields.cost ?? '')
        .trim()
        .replace(',', '.');
      const currency = String(fields.currency ?? '')
        .trim()
        .toUpperCase();
      if (Boolean(cost) !== Boolean(currency)) {
        setError(t('Enter both the service cost and its currency.'));
        return;
      }
      pending.current = {
        key: crypto.randomUUID(),
        body: {
          ...fields,
          kilometers: fields.kilometers ? Number(fields.kilometers) : null,
          cost: cost || null,
          currency: currency || null,
        },
      };
    }
    saving.current = true;
    setBusy(true);
    setError('');
    try {
      await api<ServiceRecord>(endpoint, pending.current.body, pending.current.key);
      onSaved();
    } catch (error) {
      if (error instanceof ApiError && error.status < 500) {
        pending.current = undefined;
        setError(message(error));
      } else {
        setError(t('Save could not be confirmed. Retry to recover the same record.'));
      }
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }
  return (
    <form onSubmit={(event) => void submit(event)}>
      <fieldset disabled={busy || Boolean(pending.current)}>
        <label>
          {t('Service date')}
          <input type="date" name="serviced_on" max="9999-12-31" required />
        </label>
        <label>
          {t('Work performed')}
          <input name="description" maxLength={160} required />
        </label>
        <label>
          {t('Service provider (optional)')}
          <input name="provider" maxLength={120} />
        </label>
        <label>
          {t('Mileage at service (km)')}
          <input name="kilometers" inputMode="numeric" pattern="[0-9]{1,8}" maxLength={8} />
        </label>
        <label>
          {t('Service cost (optional)')}
          <input
            name="cost"
            inputMode="decimal"
            pattern="[0-9]{1,12}([.,][0-9]{1,2})?"
            maxLength={15}
          />
        </label>
        <label>
          {t('Currency (e.g. AZN)')}
          <input name="currency" autoCapitalize="characters" pattern="[A-Za-z]{3}" maxLength={3} />
        </label>
        <label>
          {t('Notes')}
          <textarea name="notes" maxLength={1000} />
        </label>
      </fieldset>
      {error && <p role="alert">{t(error)}</p>}
      <button className="primary" disabled={busy}>
        {t(pending.current && !busy ? 'Retry save' : 'Save')}
      </button>
      <button type="button" disabled={busy} onClick={close}>
        {t('Cancel')}
      </button>
    </form>
  );
}

function ReadingForm({ path, onSaved }: { path: string; onSaved: () => void }) {
  const { t } = useLanguage();
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const key = useRef<string | undefined>(undefined);
  const saving = useRef(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving.current || !/^\d+$/.test(value)) return;
    key.current ??= crypto.randomUUID();
    saving.current = true;
    setBusy(true);
    setError('');
    try {
      await api(`${path}/odometer`, { kilometers: Number(value) }, key.current);
      key.current = undefined;
      setUncertain(false);
      setValue('');
      onSaved();
    } catch (error) {
      if (error instanceof ApiError && error.status < 500) {
        key.current = undefined;
        setUncertain(false);
        setError(message(error));
      } else {
        setUncertain(true);
        setError(t('Save could not be confirmed. Retry to recover the same record.'));
      }
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }
  return (
    <form className="inline-form" onSubmit={(event) => void submit(event)}>
      <label>
        {t('Odometer (km)')}
        <input
          inputMode="numeric"
          pattern="[0-9]{1,8}"
          maxLength={8}
          required
          value={value}
          disabled={busy || uncertain}
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      <button className="primary" disabled={busy}>
        {t(uncertain ? 'Retry save' : 'Record reading')}
      </button>
      {error && <p role="alert">{t(error)}</p>}
    </form>
  );
}
