import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { Alert, Badge, Button, Card, CardHeader, Field, Input, PageHeader } from '../../components/ui';
import { useT } from '../../i18n';

type MeResponse = components['schemas']['MeResponse'];

export function SettingsPage({ me }: { me: MeResponse }) {
  const { locale, setLocale, t } = useT();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwError, setPwError] = useState('');
  const [pwSuccess, setPwSuccess] = useState('');

  const changePassword = useMutation({
    mutationFn: async () => {
      if (newPassword !== confirmPassword) {
        throw new Error('New passwords do not match.');
      }
      const { error } = await api.POST('/api/v1/auth/password', {
        body: { current_password: currentPassword, new_password: newPassword },
      });
      if (error) throw error;
    },
    onSuccess: () => {
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPwError('');
      setPwSuccess(t('Password updated successfully.'));
    },
    onError: (err) => {
      setPwSuccess('');
      setPwError(extractErrorMessage(err));
    },
  });

  function submitPassword(e: FormEvent) {
    e.preventDefault();
    setPwError('');
    setPwSuccess('');
    changePassword.mutate();
  }

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('Settings')} title={t('Account')} />

      <Card>
        <CardHeader title={me.display_name} subtitle={me.email} />
        <div className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
          <div>
            <div className="text-xs text-ink-muted">{t('User ID')}</div>
            <div className="font-mono text-xs text-ink mt-1">{me.user_id}</div>
          </div>
          <div>
            <div className="text-xs text-ink-muted">{t('Tenant ID')}</div>
            <div className="font-mono text-xs text-ink mt-1">{me.tenant_id}</div>
          </div>
          <div>
            <div className="text-xs text-ink-muted mb-1.5">{t('Language')}</div>
            <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
              <button
                type="button"
                onClick={() => setLocale('en')}
                className={`px-3 py-1.5 font-medium cursor-pointer ${
                  locale === 'en' ? 'bg-primary text-white' : 'bg-surface text-ink-muted'
                }`}
              >
                English
              </button>
              <button
                type="button"
                onClick={() => setLocale('az')}
                className={`px-3 py-1.5 font-medium cursor-pointer ${
                  locale === 'az' ? 'bg-primary text-white' : 'bg-surface text-ink-muted'
                }`}
              >
                Azərbaycan
              </button>
            </div>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader
          title={t('Change Password')}
          subtitle="Updates your password and revokes other active sessions."
        />
        <form onSubmit={submitPassword} className="p-5 max-w-md space-y-3.5">
          {pwError && <Alert>{pwError}</Alert>}
          {pwSuccess && <Alert tone="success">{pwSuccess}</Alert>}
          <Field label={t('Current Password')} required>
            <Input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
            />
          </Field>
          <Field label={t('New Password')} required>
            <Input
              type="password"
              minLength={8}
              required
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </Field>
          <Field label={t('Confirm Password')} required>
            <Input
              type="password"
              minLength={8}
              required
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
            />
          </Field>
          <Button type="submit" variant="primary" disabled={changePassword.isPending}>
            {t('Change Password')}
          </Button>
        </form>
      </Card>

      <Card>
        <CardHeader title={t('Permissions')} subtitle={`${me.permissions.length} granted`} />
        <div className="p-5 flex flex-wrap gap-1.5">
          {me.permissions.map((perm) => (
            <Badge key={perm} tone="primary">
              {perm}
            </Badge>
          ))}
        </div>
      </Card>
    </div>
  );
}
