import { Localized, useLanguage } from './language';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import { Logo } from './icons';
import { Panel } from './components';

export function PasswordChange() {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    if (values.new_password !== values.confirm) {
      setError('The new passwords do not match.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await api('/auth/change-password', {
        current_password: values.current_password,
        new_password: values.new_password,
      });
      location.assign('/app/?passwordChanged=1');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not change password');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel title="Change password">
      <p className="muted">
        {t(
          'Changing your password signs out all your sessions. Sign in again with the new password.',
        )}
      </p>
      <form className="settings-form" onSubmit={(e) => void submit(e)}>
        {error && (
          <p className="form-error" role="alert">
            {t(error)}
          </p>
        )}
        <fieldset className="workflow-controls" disabled={busy}>
          <label>
            <Localized text={'Current password'} />
            <input
              name="current_password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={200}
            />
          </label>
          <label>
            <Localized text={'New password'} />
            <input
              name="new_password"
              type="password"
              autoComplete="new-password"
              minLength={8}
              maxLength={200}
              required
            />
          </label>
          <label>
            <Localized text={'Confirm new password'} />
            <input
              name="confirm"
              type="password"
              autoComplete="new-password"
              minLength={8}
              maxLength={200}
              required
            />
          </label>
          <button className="primary">
            {busy ? t('Changing…') : t('Change password and sign out')}
          </button>
        </fieldset>
      </form>
    </Panel>
  );
}

export function AccountRecovery({ reset }: { reset: boolean }) {
  const { t } = useLanguage();
  const [link] = useState(() => new URLSearchParams(location.hash.slice(1)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  useEffect(() => {
    if (reset && location.hash) history.replaceState(null, '', location.pathname);
  }, [reset]);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    if (reset && values.new_password !== values.confirm) {
      setError('The new passwords do not match.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      if (reset)
        await api('/auth/reset-password', {
          tenant_slug: link.get('workspace'),
          token: link.get('token'),
          new_password: values.new_password,
        });
      else await api('/auth/recover', values);
      setDone(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not complete request');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="login-page">
      <Logo />
      <section className="card login-card">
        <h1>{reset ? t('Set a new password') : t('Recover your account')}</h1>
        {done ? (
          <p role="status">
            {reset
              ? t('Password updated. All sessions were signed out. You can now sign in.')
              : t(
                  'If an active account matches, a reset link will be emailed to it. Check your inbox and spam folder.',
                )}
          </p>
        ) : reset && (!link.get('token') || !link.get('workspace')) ? (
          <p className="form-error">{t('This link is incomplete. Request a new reset link.')}</p>
        ) : (
          <form onSubmit={(e) => void submit(e)}>
            {error && (
              <p className="form-error" role="alert">
                {t(error)}
              </p>
            )}
            <fieldset className="workflow-controls" disabled={busy}>
              {reset ? (
                <>
                  <label>
                    <Localized text={'New password'} />
                    <input
                      name="new_password"
                      type="password"
                      autoComplete="new-password"
                      required
                      minLength={8}
                      maxLength={200}
                    />
                  </label>
                  <label>
                    <Localized text={'Confirm new password'} />
                    <input
                      name="confirm"
                      type="password"
                      autoComplete="new-password"
                      required
                      minLength={8}
                      maxLength={200}
                    />
                  </label>
                </>
              ) : (
                <>
                  <label>
                    <Localized text={'Company workspace'} />
                    <input
                      name="tenant_slug"
                      autoComplete="organization"
                      required
                      maxLength={100}
                    />
                  </label>
                  <label>
                    <Localized text={'Email'} />
                    <input
                      name="email"
                      type="email"
                      autoComplete="email"
                      required
                      maxLength={320}
                    />
                  </label>
                </>
              )}
              <button className="primary">
                {busy ? t('Please wait…') : reset ? t('Set password') : t('Send reset link')}
              </button>
            </fieldset>
          </form>
        )}
        <a className="preview-entry" href="/app/">
          {t('Back to sign in')}
        </a>
      </section>
    </div>
  );
}
