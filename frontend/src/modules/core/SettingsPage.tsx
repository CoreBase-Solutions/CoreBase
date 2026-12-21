import {
  IconCopy,
  IconDevices,
  IconLogout,
  IconShieldLock,
  IconTrash,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import { useToast } from '../../components/ToastProvider';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  PageHeader,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

type MeResponse = components['schemas']['MeResponse'];
type MfaSetupOut = components['schemas']['MfaSetupOut'];

export function SettingsPage({
  me,
  onSignedOutAll,
}: {
  me: MeResponse;
  onSignedOutAll?: () => void;
}) {
  const { locale, setLocale, t, formatDateTime } = useT();
  const qc = useQueryClient();
  const toast = useToast();

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwError, setPwError] = useState('');
  const [pwSuccess, setPwSuccess] = useState('');

  // MFA state
  const [mfaSetup, setMfaSetup] = useState<MfaSetupOut | null>(null);
  const [mfaCode, setMfaCode] = useState('');
  const [mfaDisableCode, setMfaDisableCode] = useState('');
  const [mfaError, setMfaError] = useState('');

  // Sessions state
  const [sessionError, setSessionError] = useState('');
  const confirmLogoutAll = useConfirm<true>();

  const sessionsQ = useQuery({
    queryKey: ['auth', 'sessions'],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/auth/sessions');
      if (error) throw error;
      return data;
    },
  });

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
      toast.success(t('Password updated successfully.'));
      void qc.invalidateQueries({ queryKey: ['auth', 'sessions'] });
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setPwSuccess('');
      setPwError(msg);
      toast.error(msg);
    },
  });

  const startMfaSetup = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/auth/mfa/setup');
      if (error) throw error;
      return data;
    },
    onSuccess: (data) => {
      setMfaError('');
      setMfaSetup(data);
      setMfaCode('');
      toast.info(t('Add the secret to your authenticator app, then enter the 6-digit code.'));
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setMfaError(msg);
      toast.error(msg);
    },
  });

  const enableMfa = useMutation({
    mutationFn: async () => {
      const { error } = await api.POST('/api/v1/auth/mfa/enable', {
        body: { code: mfaCode.trim() },
      });
      if (error) throw error;
    },
    onSuccess: () => {
      setMfaError('');
      setMfaSetup(null);
      setMfaCode('');
      toast.success(t('Two-factor authentication enabled.'));
      void qc.invalidateQueries({ queryKey: ['auth', 'me'] });
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setMfaError(msg);
      toast.error(msg);
    },
  });

  const disableMfa = useMutation({
    mutationFn: async () => {
      const { error } = await api.POST('/api/v1/auth/mfa/disable', {
        body: { code: mfaDisableCode.trim() },
      });
      if (error) throw error;
    },
    onSuccess: () => {
      setMfaError('');
      setMfaDisableCode('');
      toast.success(t('Two-factor authentication disabled.'));
      void qc.invalidateQueries({ queryKey: ['auth', 'me'] });
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setMfaError(msg);
      toast.error(msg);
    },
  });

  const revokeSession = useMutation({
    mutationFn: async (sessionId: string) => {
      const { error } = await api.DELETE('/api/v1/auth/sessions/{session_id}', {
        params: { path: { session_id: sessionId } },
      });
      if (error) throw error;
    },
    onSuccess: () => {
      setSessionError('');
      toast.success(t('Session revoked.'));
      void qc.invalidateQueries({ queryKey: ['auth', 'sessions'] });
    },
    onError: (err) => {
      const msg = extractErrorMessage(err);
      setSessionError(msg);
      toast.error(msg);
    },
  });

  const logoutAll = useMutation({
    mutationFn: async () => {
      const { error } = await api.POST('/api/v1/auth/logout-all');
      if (error) throw error;
    },
    onSuccess: () => {
      confirmLogoutAll.close();
      toast.info(t('Signed out from all devices.'));
      if (onSignedOutAll) {
        onSignedOutAll();
      } else {
        qc.clear();
        qc.setQueryData(['auth', 'me'], null);
      }
    },
    onError: (err) => {
      confirmLogoutAll.close();
      const msg = extractErrorMessage(err);
      setSessionError(msg);
      toast.error(msg);
    },
  });

  function submitPassword(e: FormEvent) {
    e.preventDefault();
    setPwError('');
    setPwSuccess('');
    changePassword.mutate();
  }

  async function copyToClipboard(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(t('Copied to clipboard.'));
    } catch {
      toast.error(t('Could not copy to clipboard.'));
    }
  }

  const sessions = sessionsQ.data ?? [];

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

      {/* Two-Factor Authentication (TOTP MFA) */}
      <Card>
        <CardHeader
          title={t('Two-Factor Authentication (TOTP MFA)')}
          subtitle={t('Protect your account with a 6-digit authenticator app code on sign in.')}
          action={
            <Badge tone={me.totp_enabled ? 'success' : 'neutral'}>
              {me.totp_enabled ? t('Enabled') : t('Disabled')}
            </Badge>
          }
        />
        <div className="p-5 space-y-4">
          {mfaError && <Alert>{mfaError}</Alert>}

          {!me.totp_enabled ? (
            mfaSetup ? (
              <form
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  setMfaError('');
                  enableMfa.mutate();
                }}
                className="space-y-4 max-w-lg"
              >
                <div className="rounded-md border border-border bg-surface-subtle p-3.5 space-y-3 text-xs">
                  <div>
                    <div className="font-medium text-ink-muted mb-1">{t('Secret Key')}</div>
                    <div className="flex items-center gap-2">
                      <code className="flex-1 rounded bg-surface border border-border px-2.5 py-1.5 font-mono text-xs text-ink break-all">
                        {mfaSetup.secret}
                      </code>
                      <Button
                        size="sm"
                        onClick={() => void copyToClipboard(mfaSetup.secret)}
                        title={t('Copy')}
                      >
                        <IconCopy size={14} />
                      </Button>
                    </div>
                  </div>
                  <div>
                    <div className="font-medium text-ink-muted mb-1">{t('Authenticator URI')}</div>
                    <div className="flex items-center gap-2">
                      <code className="flex-1 rounded bg-surface border border-border px-2.5 py-1.5 font-mono text-[11px] text-ink break-all">
                        {mfaSetup.otpauth_uri}
                      </code>
                      <Button
                        size="sm"
                        onClick={() => void copyToClipboard(mfaSetup.otpauth_uri)}
                        title={t('Copy')}
                      >
                        <IconCopy size={14} />
                      </Button>
                    </div>
                  </div>
                </div>

                <Field label={t('Verification Code (6 digits)')} required>
                  <Input
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    required
                    maxLength={6}
                    placeholder="000000"
                    className="max-w-[180px] font-mono tracking-widest tabular-nums"
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  />
                </Field>

                <div className="flex items-center gap-2">
                  <Button
                    type="submit"
                    variant="primary"
                    disabled={enableMfa.isPending || mfaCode.trim().length < 6}
                  >
                    <IconShieldLock size={15} />
                    {t('Enable 2FA')}
                  </Button>
                  <Button
                    onClick={() => {
                      setMfaSetup(null);
                      setMfaCode('');
                      setMfaError('');
                    }}
                  >
                    {t('Cancel')}
                  </Button>
                </div>
              </form>
            ) : (
              <div>
                <Button
                  variant="primary"
                  disabled={startMfaSetup.isPending}
                  onClick={() => {
                    setMfaError('');
                    startMfaSetup.mutate();
                  }}
                >
                  <IconShieldLock size={15} />
                  {t('Set up 2FA')}
                </Button>
              </div>
            )
          ) : (
            <form
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                setMfaError('');
                disableMfa.mutate();
              }}
              className="space-y-3.5 max-w-md"
            >
              <p className="text-xs text-ink-muted">
                {t('Two-factor authentication is active. Enter a current 6-digit code to disable it.')}
              </p>
              <Field label={t('Current 6-digit code')} required>
                <Input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  required
                  maxLength={6}
                  placeholder="000000"
                  className="max-w-[180px] font-mono tracking-widest tabular-nums"
                  value={mfaDisableCode}
                  onChange={(e) => setMfaDisableCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                />
              </Field>
              <Button
                type="submit"
                variant="danger"
                disabled={disableMfa.isPending || mfaDisableCode.trim().length < 6}
              >
                {t('Disable 2FA')}
              </Button>
            </form>
          )}
        </div>
      </Card>

      {/* Active Sessions */}
      <Card>
        <CardHeader
          title={t('Active Sessions')}
          subtitle={t('Devices currently signed in to your account.')}
          action={
            <Button
              size="sm"
              variant="danger"
              disabled={logoutAll.isPending}
              onClick={() => confirmLogoutAll.ask(true)}
            >
              <IconLogout size={14} />
              {t('Sign out all devices')}
            </Button>
          }
        />

        {sessionError && (
          <div className="p-4">
            <Alert>{sessionError}</Alert>
          </div>
        )}

        {sessionsQ.isError && (
          <QueryError
            error={sessionsQ.error}
            onRetry={() => void sessionsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {!sessionsQ.isError && !sessionsQ.isLoading && sessions.length === 0 ? (
          <EmptyState title={t('No records found')} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Device / User Agent')}</th>
                  <th className="px-4 py-2.5">{t('IP Address')}</th>
                  <th className="px-4 py-2.5">{t('Created')}</th>
                  <th className="px-4 py-2.5">{t('Expires')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {sessions.map((s) => (
                  <tr key={s.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2 min-w-0">
                        <IconDevices size={15} className="text-ink-muted shrink-0" />
                        <span
                          className="text-xs text-ink truncate max-w-[260px]"
                          title={s.user_agent ?? undefined}
                        >
                          {s.user_agent || '—'}
                        </span>
                        {s.is_current && <Badge tone="primary">{t('Current')}</Badge>}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-muted tabular-nums">
                      {s.ip_address || '—'}
                    </td>
                    <td className="px-4 py-3 text-xs text-ink-muted tabular-nums">
                      {formatDateTime(s.created_at)}
                    </td>
                    <td className="px-4 py-3 text-xs text-ink-muted tabular-nums">
                      {formatDateTime(s.expires_at)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      {!s.is_current ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={revokeSession.isPending}
                          onClick={() => revokeSession.mutate(s.id)}
                          title={t('Revoke')}
                        >
                          <IconTrash size={14} />
                          {t('Revoke')}
                        </Button>
                      ) : (
                        <span className="text-xs text-ink-subtle">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title={t('Change Password')}
          subtitle={t('Updates your password and revokes other active sessions.')}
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

      <ConfirmDialog
        open={confirmLogoutAll.target !== null}
        title={t('Sign out all devices')}
        message={t(
          'Are you sure you want to revoke all active sessions? You will be signed out on this device as well.',
        )}
        confirmLabel={t('Sign out all devices')}
        variant="danger"
        loading={logoutAll.isPending}
        onCancel={confirmLogoutAll.close}
        onConfirm={() => logoutAll.mutate()}
      />
    </div>
  );
}
