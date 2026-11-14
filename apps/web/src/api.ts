import { azerbaijani } from './translations-az.ts';

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, message: string, detail = message) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export async function api<T>(
  path: string,
  body?: unknown,
  idempotencyKey?: string,
  method?: 'PATCH' | 'PUT' | 'DELETE',
): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    method: method ?? (body === undefined ? 'GET' : 'POST'),
    credentials: 'same-origin',
    headers: {
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    let message =
      response.status === 401
        ? 'Your session has ended. Please sign in again.'
        : response.status === 403
          ? 'You do not have access to this action, or the module is not active.'
          : response.status === 404
            ? 'This feature is not available in this deployment.'
            : 'We could not complete that request. Please try again.';
    if (response.status === 422) message = 'Please check the form fields and try again.';
    if (
      response.status === 409 ||
      (path.startsWith('/accounting/') && [400, 404].includes(response.status)) ||
      (path.endsWith('/invite') && response.status === 503) ||
      (path.startsWith('/auth/') && [400, 503].includes(response.status))
    ) {
      const problem = await response.json().catch(() => null);
      if (typeof problem?.detail === 'string') message = problem.detail;
      else if (path.startsWith('/accounting/') && typeof problem?.detail?.message === 'string')
        message = problem.detail.message;
    }
    const localized = typeof document !== 'undefined' && document.documentElement.lang === 'az';
    if (localized) {
      const key = Object.hasOwn(azerbaijani, message)
        ? message
        : response.status === 409
          ? 'The request conflicts with current data. Reload and try again.'
          : 'We could not complete that request. Please try again.';
      throw new ApiError(response.status, azerbaijani[key], message);
    }
    throw new ApiError(response.status, message);
  }
  return response.status === 204 ? (undefined as T) : (response.json() as Promise<T>);
}

export type User = { display_name: string; email: string; user_id: string; tenant_id: string };
export type Workspace = { modules: string[]; permissions: string[] };
export type DataRow = Record<string, string | number | boolean | null>;

export function csv(rows: DataRow[]): string {
  const keys = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  const cell = (value: unknown) => {
    let text = String(value ?? '');
    // Spreadsheet exports must not execute user-controlled formulas.
    if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
    return `"${text.replaceAll('"', '""')}"`;
  };
  return [keys.map(cell).join(','), ...rows.map((r) => keys.map((k) => cell(r[k])).join(','))].join(
    '\r\n',
  );
}

export function download(rows: DataRow[], name: string) {
  const bom = document.documentElement.lang === 'az' ? '\uFEFF' : '';
  const url = URL.createObjectURL(new Blob([bom, csv(rows)], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `corebase-${name}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
