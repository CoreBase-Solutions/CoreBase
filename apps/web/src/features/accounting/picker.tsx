import { Localized, useLanguage } from '../../language';
import { useAccountingPage } from './data';

export function PageControls({ previous, next }: { previous?: () => void; next?: () => void }) {
  const { t } = useLanguage();
  if (!previous && !next) return null;
  return (
    <nav className="pagination" aria-label={t('Accounting pages')}>
      <button type="button" className="secondary" disabled={!previous} onClick={previous}>
        <Localized text={'Previous page'} />
      </button>
      <button type="button" className="secondary" disabled={!next} onClick={next}>
        <Localized text={'Next page'} />
      </button>
    </nav>
  );
}

export function AccountingPicker<T extends { id: string }>({
  path,
  name,
  value,
  onChange,
  label,
  eligible,
}: {
  path: string;
  name: string;
  value: T | null;
  onChange: (value: T | null) => void;
  label: (value: T) => string;
  eligible?: (value: T) => boolean;
}) {
  const { t } = useLanguage();
  const page = useAccountingPage<T>(path);
  if (value) {
    return (
      <p>
        {t(name)}: <strong>{label(value)}</strong>{' '}
        <button type="button" onClick={() => onChange(null)}>
          {t(`Change ${name.toLowerCase()}`)}
        </button>
      </p>
    );
  }
  if (page.loading)
    return (
      <p role="status">
        {t('Loading') + ' '}
        {name.toLowerCase()}
        {' ' + t('options…')}
      </p>
    );
  if (page.error)
    return (
      <p role="alert">
        {t(page.error)}{' '}
        <button type="button" onClick={page.reload}>
          <Localized text={'Try again'} />
        </button>
      </p>
    );
  const choices = eligible ? page.items.filter(eligible) : page.items;
  return (
    <div>
      {choices.length ? (
        <label>
          {t(name)}
          <select
            aria-label={t(name)}
            value=""
            onChange={(event) =>
              onChange(choices.find((choice) => choice.id === event.target.value) ?? null)
            }
          >
            <option value="">{t(`Choose ${name.toLowerCase()}`)}</option>
            {choices.map((choice) => (
              <option key={choice.id} value={choice.id}>
                {label(choice)}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <p>
          {t('No eligible') + ' '}
          {name.toLowerCase()}
          {' ' + t('options on this page.')}
        </p>
      )}
      <PageControls previous={page.previous} next={page.next} />
    </div>
  );
}
