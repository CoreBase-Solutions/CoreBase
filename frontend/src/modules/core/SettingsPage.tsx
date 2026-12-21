import {
  IconApi,
  IconCopy,
  IconDevices,
  IconLogout,
  IconPlus,
  IconSend,
  IconShieldLock,
  IconTrash,
  IconWebhook,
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
  Modal,
  PageHeader,
  QueryError,
} from '../../components/ui';
import { useT } from '../../i18n';

type MeResponse = components['schemas']['MeResponse'];
type MfaSetupOut = components['schemas']['MfaSetupOut'];
type ApiKeyOut = components['schemas']['ApiKeyOut'];
type ApiKeyCreatedOut = components['schemas']['ApiKeyCreatedOut'];
type WebhookCreatedOut = components['schemas']['WebhookCreatedOut'];
type WebhookTestOut = components['schemas']['WebhookTestOut'];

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

      {me.permissions.includes('core.user.write') && (
        <ApiKeysAndWebhooksSection copyToClipboard={copyToClipboard} />
      )}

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

const DEFAULT_API_SCOPES = ['read', 'write', 'invoicing', 'inventory', 'accounting', 'pos'];

function ApiKeysAndWebhooksSection({
  copyToClipboard,
}: {
  copyToClipboard: (text: string) => Promise<void>;
}) {
  const { t, formatDateTime } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  // API Keys state
  const [keyModalOpen, setKeyModalOpen] = useState(false);
  const [keyName, setKeyName] = useState('');
  const [selectedScopes, setSelectedScopes] = useState<string[]>(['read']);
  const [keyFormError, setKeyFormError] = useState('');
  const [createdKey, setCreatedKey] = useState<ApiKeyCreatedOut | null>(null);
  const confirmRevokeKey = useConfirm<ApiKeyOut>();

  // Webhooks state
  const [whModalOpen, setWhModalOpen] = useState(false);
  const [whName, setWhName] = useState('');
  const [whUrl, setWhUrl] = useState('');
  const [whEvents, setWhEvents] = useState('invoice.issued, payment.recorded');
  const [whFormError, setWhFormError] = useState('');
  const [createdWebhook, setCreatedWebhook] = useState<WebhookCreatedOut | null>(null);
  const [lastWebhookTest, setLastWebhookTest] = useState<{
    name: string;
    result: WebhookTestOut;
  } | null>(null);

  const apiKeysQ = useQuery({
    queryKey: ['core', 'api-keys'],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/core/api-keys');
      if (error) throw error;
      return data;
    },
  });

  const webhooksQ = useQuery({
    queryKey: ['core', 'webhooks'],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/core/webhooks');
      if (error) throw error;
      return data;
    },
  });

  const createApiKey = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/core/api-keys', {
        body: {
          name: keyName.trim(),
          scopes: selectedScopes.length > 0 ? selectedScopes : ['read'],
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (created) => {
      setKeyModalOpen(false);
      setCreatedKey(created);
      void qc.invalidateQueries({ queryKey: ['core', 'api-keys'] });
      toast.success(t('API key created. Copy the secret now — it will not be shown again.'));
    },
    onError: (err) => setKeyFormError(extractErrorMessage(err)),
  });

  const revokeApiKey = useMutation({
    mutationFn: async (keyId: string) => {
      const { error } = await api.DELETE('/api/v1/core/api-keys/{key_id}', {
        params: { path: { key_id: keyId } },
      });
      if (error) throw error;
    },
    onSuccess: () => {
      confirmRevokeKey.close();
      void qc.invalidateQueries({ queryKey: ['core', 'api-keys'] });
      toast.success(t('API key revoked.'));
    },
    onError: (err) => {
      confirmRevokeKey.close();
      toast.error(extractErrorMessage(err));
    },
  });

  const createWebhook = useMutation({
    mutationFn: async () => {
      const parsedEvents = whEvents
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const { data, error } = await api.POST('/api/v1/core/webhooks', {
        body: {
          name: whName.trim(),
          url: whUrl.trim(),
          event_types: parsedEvents.length > 0 ? parsedEvents : ['invoice.issued'],
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (created) => {
      setWhModalOpen(false);
      setCreatedWebhook(created);
      void qc.invalidateQueries({ queryKey: ['core', 'webhooks'] });
      toast.success(t('Webhook endpoint created. Copy the signing secret now.'));
    },
    onError: (err) => setWhFormError(extractErrorMessage(err)),
  });

  const testWebhook = useMutation({
    mutationFn: async (ep: { id: string; name: string }) => {
      const { data, error } = await api.POST('/api/v1/core/webhooks/{webhook_id}/test', {
        params: { path: { webhook_id: ep.id } },
      });
      if (error) throw error;
      return { name: ep.name, result: data };
    },
    onSuccess: (res) => {
      setLastWebhookTest(res);
      toast.success(t('HMAC-SHA256 test webhook enqueued into Outbox.'));
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  });

  function toggleScope(scope: string) {
    setSelectedScopes((prev) =>
      prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope],
    );
  }

  const apiKeys = apiKeysQ.data ?? [];
  const webhooks = webhooksQ.data ?? [];

  return (
    <div className="space-y-5">
      {/* Public API Keys */}
      <Card>
        <CardHeader
          title={t('Public API Keys')}
          subtitle={t(
            'Issue scoped cb_live_... keys for server-to-server integrations and ERP automation.',
          )}
          action={
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                setKeyFormError('');
                setKeyName('');
                setSelectedScopes(['read']);
                setKeyModalOpen(true);
              }}
            >
              <IconPlus size={14} />
              {t('New API Key')}
            </Button>
          }
        />

        {createdKey && (
          <div className="p-4 border-b border-border">
            <Alert tone="success">
              <div className="space-y-2 text-xs">
                <div className="font-semibold flex items-center justify-between gap-2">
                  <span>
                    {t('One-Time API Key Secret')} ({createdKey.name})
                  </span>
                  <Button size="sm" variant="secondary" onClick={() => setCreatedKey(null)}>
                    {t('Dismiss')}
                  </Button>
                </div>
                <p>
                  {t(
                    'Store this secret safely now. For your security, it will never be displayed again.',
                  )}
                </p>
                <div className="flex items-center gap-2">
                  <code className="flex-1 rounded bg-surface border border-border px-2.5 py-1.5 font-mono text-xs text-ink break-all">
                    {createdKey.plain_secret}
                  </code>
                  <Button
                    size="sm"
                    onClick={() => void copyToClipboard(createdKey.plain_secret)}
                    title={t('Copy')}
                  >
                    <IconCopy size={14} />
                    {t('Copy')}
                  </Button>
                </div>
              </div>
            </Alert>
          </div>
        )}

        {apiKeysQ.isError && (
          <QueryError
            error={apiKeysQ.error}
            onRetry={() => void apiKeysQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {!apiKeysQ.isError && !apiKeysQ.isLoading && apiKeys.length === 0 ? (
          <EmptyState
            title={t('No API keys yet')}
            description={t('Create an API key to authenticate external integrations.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Name')}</th>
                  <th className="px-4 py-2.5">{t('Key Prefix')}</th>
                  <th className="px-4 py-2.5">{t('Scopes')}</th>
                  <th className="px-4 py-2.5">{t('Last Used')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {apiKeys.map((k) => (
                  <tr key={k.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2">
                        <IconApi size={15} className="text-ink-muted shrink-0" />
                        <span className="font-medium text-ink">{k.name}</span>
                      </div>
                      <div className="text-[11px] text-ink-muted tabular-nums">
                        {formatDateTime(k.created_at)}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-primary">
                      {k.key_prefix}…
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {k.scopes.map((sc) => (
                          <Badge key={sc} tone="neutral">
                            {sc}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs text-ink-muted tabular-nums">
                      {k.last_used_at ? formatDateTime(k.last_used_at) : t('Never')}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={k.is_active ? 'success' : 'neutral'}>
                        {k.is_active ? t('Active') : t('Revoked')}
                      </Badge>
                    </td>
                    <td className="px-5 py-3 text-right">
                      {k.is_active ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={revokeApiKey.isPending}
                          onClick={() => confirmRevokeKey.ask(k)}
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

      {/* Outbound Webhooks */}
      <Card>
        <CardHeader
          title={t('Outbound Webhooks')}
          subtitle={t(
            'Receive real-time HMAC-SHA256 signed ERP events delivered via the transactional Outbox.',
          )}
          action={
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                setWhFormError('');
                setWhName('');
                setWhUrl('');
                setWhEvents('invoice.issued, payment.recorded');
                setWhModalOpen(true);
              }}
            >
              <IconPlus size={14} />
              {t('New Webhook')}
            </Button>
          }
        />

        {createdWebhook && (
          <div className="p-4 border-b border-border">
            <Alert tone="success">
              <div className="space-y-2 text-xs">
                <div className="font-semibold flex items-center justify-between gap-2">
                  <span>
                    {t('One-Time Webhook Signing Secret')} ({createdWebhook.name})
                  </span>
                  <Button size="sm" variant="secondary" onClick={() => setCreatedWebhook(null)}>
                    {t('Dismiss')}
                  </Button>
                </div>
                <p>
                  {t(
                    'Use this whsec_... secret to verify the X-CoreBase-Signature HMAC-SHA256 header.',
                  )}
                </p>
                <div className="flex items-center gap-2">
                  <code className="flex-1 rounded bg-surface border border-border px-2.5 py-1.5 font-mono text-xs text-ink break-all">
                    {createdWebhook.signing_secret}
                  </code>
                  <Button
                    size="sm"
                    onClick={() => void copyToClipboard(createdWebhook.signing_secret)}
                    title={t('Copy')}
                  >
                    <IconCopy size={14} />
                    {t('Copy')}
                  </Button>
                </div>
              </div>
            </Alert>
          </div>
        )}

        {lastWebhookTest && (
          <div className="p-4 border-b border-border">
            <Alert tone="success">
              <div className="space-y-1.5 text-xs">
                <div className="font-semibold flex items-center justify-between gap-2">
                  <span>
                    {t('Test Webhook Enqueued')} ({lastWebhookTest.name})
                  </span>
                  <Button size="sm" variant="secondary" onClick={() => setLastWebhookTest(null)}>
                    {t('Dismiss')}
                  </Button>
                </div>
                <div>
                  {t('Outbox Idempotency Key')}:{' '}
                  <code className="font-mono bg-surface/70 px-1.5 py-0.5 rounded">
                    {lastWebhookTest.result.outbox_idempotency_key}
                  </code>
                </div>
                <div className="flex items-center gap-2">
                  <span className="shrink-0">HMAC-SHA256:</span>
                  <code className="flex-1 font-mono bg-surface/70 px-1.5 py-0.5 rounded truncate">
                    {lastWebhookTest.result.signature}
                  </code>
                  <Button
                    size="sm"
                    onClick={() => void copyToClipboard(lastWebhookTest.result.signature)}
                    title={t('Copy')}
                  >
                    <IconCopy size={13} />
                  </Button>
                </div>
              </div>
            </Alert>
          </div>
        )}

        {webhooksQ.isError && (
          <QueryError
            error={webhooksQ.error}
            onRetry={() => void webhooksQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {!webhooksQ.isError && !webhooksQ.isLoading && webhooks.length === 0 ? (
          <EmptyState
            title={t('No outbound webhooks yet')}
            description={t(
              'Register an HTTPS endpoint to subscribe to CoreBase ERP events with HMAC-SHA256 signatures.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Endpoint')}</th>
                  <th className="px-4 py-2.5">{t('Event Types')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {webhooks.map((ep) => (
                  <tr key={ep.id} className="hover:bg-surface-subtle/60">
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2">
                        <IconWebhook size={15} className="text-ink-muted shrink-0" />
                        <span className="font-medium text-ink">{ep.name}</span>
                      </div>
                      <div className="font-mono text-xs text-ink-muted truncate max-w-md">
                        {ep.url}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {ep.event_types.map((ev) => (
                          <Badge key={ev} tone="primary">
                            {ev}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={ep.is_active ? 'success' : 'neutral'}>
                        {ep.is_active ? t('Active') : t('Inactive')}
                      </Badge>
                    </td>
                    <td className="px-5 py-3 text-right">
                      <Button
                        size="sm"
                        disabled={testWebhook.isPending}
                        onClick={() => testWebhook.mutate({ id: ep.id, name: ep.name })}
                      >
                        <IconSend size={14} />
                        {t('Send Test')}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Create API Key Modal */}
      <Modal open={keyModalOpen} onClose={() => setKeyModalOpen(false)} title={t('New API Key')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setKeyFormError('');
            createApiKey.mutate();
          }}
          className="space-y-3.5"
        >
          {keyFormError && <Alert>{keyFormError}</Alert>}
          <Field label={t('Key Name')} required>
            <Input
              required
              placeholder={t('BI Warehouse Sync / E-Commerce Bridge')}
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
            />
          </Field>
          <div>
            <div className="text-xs font-medium text-ink mb-2">{t('Scopes')}</div>
            <div className="flex flex-wrap gap-2">
              {DEFAULT_API_SCOPES.map((sc) => {
                const active = selectedScopes.includes(sc);
                return (
                  <button
                    key={sc}
                    type="button"
                    onClick={() => toggleScope(sc)}
                    className={`px-2.5 py-1 rounded-md border text-xs font-medium cursor-pointer transition-colors ${
                      active
                        ? 'bg-primary text-white border-primary'
                        : 'bg-surface text-ink-muted border-border hover:text-ink'
                    }`}
                  >
                    {sc}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setKeyModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createApiKey.isPending}>
              {t('Create API Key')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Create Webhook Modal */}
      <Modal open={whModalOpen} onClose={() => setWhModalOpen(false)} title={t('New Webhook')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setWhFormError('');
            createWebhook.mutate();
          }}
          className="space-y-3.5"
        >
          {whFormError && <Alert>{whFormError}</Alert>}
          <Field label={t('Webhook Name')} required>
            <Input
              required
              placeholder={t('Billing Notifications')}
              value={whName}
              onChange={(e) => setWhName(e.target.value)}
            />
          </Field>
          <Field label={t('Target URL')} required>
            <Input
              type="url"
              required
              placeholder="https://example.com/webhooks/corebase"
              value={whUrl}
              onChange={(e) => setWhUrl(e.target.value)}
            />
          </Field>
          <Field label={t('Event Types (comma-separated)')} required>
            <Input
              required
              placeholder="invoice.issued, payment.recorded"
              value={whEvents}
              onChange={(e) => setWhEvents(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setWhModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createWebhook.isPending}>
              {t('Create Webhook')}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={confirmRevokeKey.target !== null}
        title={t('Revoke API Key')}
        message={
          confirmRevokeKey.target
            ? `${t('Are you sure you want to revoke API key')} "${confirmRevokeKey.target.name}" (${confirmRevokeKey.target.key_prefix}…)? ${t('Integrations using this key will immediately stop authenticating.')}`
            : ''
        }
        confirmLabel={t('Revoke')}
        variant="danger"
        loading={revokeApiKey.isPending}
        onCancel={confirmRevokeKey.close}
        onConfirm={() => {
          if (confirmRevokeKey.target) revokeApiKey.mutate(confirmRevokeKey.target.id);
        }}
      />
    </div>
  );
}
