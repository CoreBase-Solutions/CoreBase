import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { Alert, Button, Card, Field, Input } from '../../components/ui';
import { useT } from '../../i18n';

interface LoginPageProps {
  onLoggedIn: () => void;
}

export function LoginPage({ onLoggedIn }: LoginPageProps) {
  const { locale, setLocale, t } = useT();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [tenantSlug, setTenantSlug] = useState('');
  const [totpCode, setTotpCode] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const totpRef = useRef<HTMLInputElement | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const { error: apiErr } = await api.POST('/api/v1/auth/login', {
        body: {
          email: email.trim(),
          password,
          tenant_slug: tenantSlug.trim() || null,
          totp_code: totpCode.trim() || null,
        },
      });
      if (apiErr) {
        const message = extractErrorMessage(apiErr, 'Invalid credentials.');
        setError(message);
        if (/totp|mfa|2fa|two-factor|authenticator/i.test(message)) {
          totpRef.current?.focus();
        }
        return;
      }
      onLoggedIn();
    } catch (err) {
      setError(extractErrorMessage(err, 'Unable to reach CoreBase API.'));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-full bg-canvas flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-md bg-primary text-white font-bold text-sm flex items-center justify-center shadow-xs">
              CB
            </div>
            <div>
              <div className="text-base font-semibold text-ink leading-tight">CoreBase</div>
              <div className="text-xs text-ink-muted">Business Operating System</div>
            </div>
          </div>

          <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
            <button
              type="button"
              onClick={() => setLocale('en')}
              className={`px-2 py-1 font-medium cursor-pointer ${
                locale === 'en' ? 'bg-primary text-white' : 'bg-surface text-ink-muted'
              }`}
            >
              EN
            </button>
            <button
              type="button"
              onClick={() => setLocale('az')}
              className={`px-2 py-1 font-medium cursor-pointer ${
                locale === 'az' ? 'bg-primary text-white' : 'bg-surface text-ink-muted'
              }`}
            >
              AZ
            </button>
          </div>
        </div>

        <Card className="p-6">
          <h1 className="text-lg font-semibold text-ink mb-5">{t('Sign in to CoreBase')}</h1>
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && <Alert tone="danger">{error}</Alert>}

            <Field label={t('Email')} required>
              <Input
                type="email"
                autoComplete="email"
                required
                placeholder="admin@company.az"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>

            <Field label={t('Password')} required>
              <Input
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>

            <Field label={t('Workspace slug (optional)')}>
              <Input
                type="text"
                placeholder="acme"
                value={tenantSlug}
                onChange={(e) => setTenantSlug(e.target.value)}
              />
            </Field>

            <Field label={t('Authenticator code (2FA, optional)')}>
              <input
                ref={totpRef}
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                placeholder="000000"
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                className="w-full h-9 rounded-md border border-border-strong bg-surface px-3 text-sm font-mono tracking-widest tabular-nums text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/15"
              />
            </Field>

            <Button type="submit" variant="primary" className="w-full" disabled={submitting}>
              {submitting ? t('Signing in…') : t('Sign in')}
            </Button>
          </form>
        </Card>
      </div>
    </div>
  );
}
