import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api, extractErrorMessage, postMultipart, setUnauthorizedHandler } from '../client';

describe('api client', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    document.cookie = 'corebase_csrf=test-csrf-token; path=/';
  });

  afterEach(() => {
    setUnauthorizedHandler(null);
    globalThis.fetch = originalFetch;
    document.cookie = 'corebase_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
    vi.restoreAllMocks();
  });

  it('attaches X-CSRF-Token header on mutating openapi-fetch requests', async () => {
    let capturedCsrf: string | null = null;
    const mockFetch = vi.fn(async (input: RequestInfo | URL) => {
      const req = input as Request;
      capturedCsrf = req.headers.get('X-CSRF-Token');
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }) as typeof fetch;

    await api.POST('/api/v1/auth/logout', {
      baseUrl: 'http://localhost',
      fetch: mockFetch,
    });
    expect(capturedCsrf).toBe('test-csrf-token');
  });

  it('fires unauthorized handler on 401 for non-auth endpoints and skips /login and /me', async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    const mockFetch = vi.fn(async () => {
      return new Response(JSON.stringify({ detail: 'Unauthorized' }), {
        status: 401,
        headers: { 'content-type': 'application/json' },
      });
    }) as typeof fetch;

    await api.GET('/api/v1/auth/me', {
      baseUrl: 'http://localhost',
      fetch: mockFetch,
    });
    await api.POST('/api/v1/auth/login', {
      baseUrl: 'http://localhost',
      fetch: mockFetch,
      body: { email: 'a@b.az', password: 'secret', tenant_slug: null },
    });
    expect(onUnauthorized).not.toHaveBeenCalled();

    const res = await api.GET('/api/v1/companies', {
      baseUrl: 'http://localhost',
      fetch: mockFetch,
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect((res.error as unknown as { status?: number })?.status).toBe(401);
  });

  it('handles non-JSON gateway/size error responses in postMultipart safely', async () => {
    globalThis.fetch = vi.fn(async () => {
      return new Response('<html><body>502 Bad Gateway</body></html>', {
        status: 502,
        statusText: 'Bad Gateway',
        headers: { 'content-type': 'text/html' },
      });
    }) as typeof fetch;

    const fd = new FormData();
    await expect(postMultipart('/api/v1/attachments', fd)).rejects.toThrow(
      '<html><body>502 Bad Gateway</body></html>',
    );
  });

  it('fires unauthorized handler on 401 from postMultipart and attaches CSRF token', async () => {
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    let capturedHeaders: Record<string, string> | undefined;
    globalThis.fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      capturedHeaders = init?.headers as Record<string, string> | undefined;
      return new Response(JSON.stringify({ detail: 'Session expired' }), {
        status: 401,
        headers: { 'content-type': 'application/json' },
      });
    }) as typeof fetch;

    const fd = new FormData();
    await expect(postMultipart('/api/v1/attachments', fd)).rejects.toThrow('Session expired');
    expect(capturedHeaders?.['X-CSRF-Token']).toBe('test-csrf-token');
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('extractErrorMessage parses FastAPI detail strings, validation arrays, and Error objects', () => {
    expect(extractErrorMessage({ detail: 'Forbidden' })).toBe('Forbidden');
    expect(extractErrorMessage({ detail: [{ msg: 'Field required' }] })).toBe('Field required');
    expect(extractErrorMessage({ title: 'Conflict' })).toBe('Conflict');
    expect(extractErrorMessage(new Error('Boom'))).toBe('Boom');
    expect(extractErrorMessage(null, 'Fallback')).toBe('Fallback');
  });
});
