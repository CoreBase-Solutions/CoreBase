import createClient from 'openapi-fetch';
import type { paths } from './schema';

const MUTATING = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

function readCookie(name: string): string {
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
});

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
