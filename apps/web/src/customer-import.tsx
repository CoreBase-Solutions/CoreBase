import { useLanguage } from './language';
import { TableScroll } from './table-scroll';
import { useRef, useState } from 'react';
import { api, download } from './api';
import { Modal } from './components';
import { CustomerCsvError, parseCustomers } from './csv-import';
import type { CustomerImportRow } from './csv-import';

export function CustomerImport({
  organizationsOnly,
  onClose,
  onSaved,
}: {
  organizationsOnly: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t, language } = useLanguage();
  const [rows, setRows] = useState<CustomerImportRow[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');
  const key = useRef(crypto.randomUUID());
  async function read(file?: File) {
    setRows([]);
    setError('');
    setName(file?.name ?? '');
    key.current = crypto.randomUUID();
    const requestKey = key.current;
    if (!file) return;
    if (file.size > 256 * 1024) {
      setError('Choose a CSV smaller than 256 KB.');
      return;
    }
    try {
      const content = await file.text();
      if (key.current !== requestKey) return;
      const parsed = parseCustomers(content);
      if (organizationsOnly && parsed.some((row) => row.party_kind !== 'organization'))
        throw new Error('Companies accepts organizations only. Remove person rows from this file.');
      setRows(parsed);
    } catch (e) {
      if (key.current !== requestKey) return;
      setError(
        e instanceof CustomerCsvError
          ? t('Row {0}: {1}', e.line, t(e.reason))
          : e instanceof Error
            ? e.message
            : 'Could not read CSV',
      );
    }
  }
  async function commit() {
    setBusy(true);
    setError('');
    try {
      await api('/foundation/parties/import', { rows }, key.current);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not import customers');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Import customers"
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <p className="muted">
        {t(
          'Use a CSV with columns name, type, email and phone. Only name is required; type defaults to organization. Up to 200 customers per file.',
        )}
      </p>
      <p className="muted">
        {t(
          'Imports add new shared customers. They do not update existing customers or create CRM contact records. All rows are validated before saving.',
        )}
      </p>
      <button
        type="button"
        className="secondary"
        onClick={() =>
          download(
            language === 'az'
              ? [{ Ad: '', Növ: '', 'E-poçt': '', Telefon: '' }]
              : [{ name: '', type: '', email: '', phone: '' }],
            language === 'az' ? 'musteri-sablonu' : 'customer-template',
          )
        }
      >
        {t('Download CSV template')}
      </button>
      <label>
        {t('CSV file')}
        <input
          type="file"
          accept=".csv,text/csv"
          disabled={busy}
          onChange={(e) => void read(e.target.files?.[0])}
        />
      </label>
      {error && (
        <p className="form-error" role="alert">
          {t(error)}
        </p>
      )}
      {rows.length > 0 && (
        <>
          <p>
            {name}: {rows.length}
            {' ' + t('validated customers. Previewing the first')} {Math.min(rows.length, 10)}.
          </p>
          <TableScroll label="Customer import preview">
            <table>
              <thead>
                <tr>
                  <th>{t('Name')}</th>
                  <th>{t('Type')}</th>
                  <th>{t('Email')}</th>
                  <th>{t('Phone')}</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(0, 10).map((row, i) => (
                  <tr key={i}>
                    <td>{row.name}</td>
                    <td>{t(row.party_kind)}</td>
                    <td>{row.email}</td>
                    <td>{row.phone}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
          <button className="primary" disabled={busy} onClick={() => void commit()}>
            {busy ? t('Importing…') : t('Import {0} customers', rows.length)}
          </button>
        </>
      )}
    </Modal>
  );
}
