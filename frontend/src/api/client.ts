import createClient from 'openapi-fetch';
import type { paths } from './schema';

const MUTATING = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const UNAUTHORIZED_EXCLUDED_PATHS = new Set(['/api/v1/auth/login', '/api/v1/auth/me']);

type UnauthorizedHandler = () => void;

let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null) {
  unauthorizedHandler = handler;
}

function getPathname(rawUrl: string): string {
  try {
    const base = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
    return new URL(rawUrl, base).pathname;
  } catch {
    return rawUrl.split('?')[0] ?? rawUrl;
  }
}

function notifyUnauthorizedIfApplicable(url: string) {
  const pathname = getPathname(url);
  if (!UNAUTHORIZED_EXCLUDED_PATHS.has(pathname)) {
    unauthorizedHandler?.();
  }
}

function readCookie(name: string): string {
  if (typeof document === 'undefined') return '';
  const prefix = `${name}=`;
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return '';
}

export const api = createClient<paths>({
  baseUrl: '',
  credentials: 'include',
});

api.use({
  onRequest({ request }) {
    if (MUTATING.has(request.method.toUpperCase())) {
      const csrf = readCookie('corebase_csrf');
      if (csrf) {
        request.headers.set('X-CSRF-Token', csrf);
      }
    }
    return request;
  },
  async onResponse({ request, response }) {
    if (response.status === 401) {
      notifyUnauthorizedIfApplicable(request.url);
    }
    if (response.status >= 400 && response.status < 500) {
      const contentType = response.headers.get('content-type') ?? '';
      if (contentType.includes('application/json') || contentType.includes('+json')) {
        try {
          const parsed = (await response.clone().json()) as unknown;
          if (parsed && typeof parsed === 'object' && !Array.isArray(parsed) && !('status' in parsed)) {
            const headers = new Headers(response.headers);
            headers.delete('content-length');
            return new Response(
              JSON.stringify({ ...(parsed as Record<string, unknown>), status: response.status }),
              {
                status: response.status,
                statusText: response.statusText,
                headers,
              },
            );
          }
        } catch {
          // Leave original response untouched when body is not valid JSON
        }
      }
    }
    return response;
  },
});

export async function postMultipart<T>(url: string, formData: FormData): Promise<T> {
  const csrf = readCookie('corebase_csrf');
  const headers: Record<string, string> = {};
  if (csrf) headers['X-CSRF-Token'] = csrf;
  const resp = await fetch(url, {
    method: 'POST',
    credentials: 'include',
    headers,
    body: formData,
  });
  if (resp.status === 401) {
    notifyUnauthorizedIfApplicable(url);
  }
  const text = await resp.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text) as unknown;
    } catch {
      payload = { detail: text.slice(0, 200) || resp.statusText };
    }
  }
  if (!resp.ok) {
    const err = new Error(extractErrorMessage(payload, `Upload failed (${resp.status})`));
    (err as Error & { status?: number }).status = resp.status;
    throw err;
  }
  return payload as T;
}

export function extractErrorMessage(error: unknown, fallback = 'Request failed.'): string {
  if (error && typeof error === 'object') {
    const rec = error as Record<string, unknown>;
    if (typeof rec.detail === 'string' && rec.detail.trim()) return rec.detail;
    if (Array.isArray(rec.detail) && rec.detail.length > 0) {
      const first = rec.detail[0] as Record<string, unknown>;
      if (typeof first?.msg === 'string') return first.msg;
    }
    if (typeof rec.title === 'string' && rec.title.trim()) return rec.title;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}
