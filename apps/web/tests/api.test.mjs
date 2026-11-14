import assert from 'node:assert/strict';
import { test } from 'node:test';
import { api, ApiError, csv } from '../src/api.ts';

test('CSV output escapes values and neutralizes spreadsheet formulas', () => {
  const output = csv([{ name: '=HYPERLINK("evil")', note: 'a,b\nc' }]);
  assert.ok(output.includes('"\'=HYPERLINK(""evil"")"'));
  assert.ok(output.includes('"a,b\nc"'));
  assert.ok(output.startsWith('"name","note"\r\n'));
});

test('API uses same-origin cookies without persisting bearer tokens', async () => {
  const original = globalThis.fetch;
  let request;
  globalThis.fetch = async (path, options) => {
    request = { path, options };
    return new globalThis.Response(JSON.stringify({ id: 'saved' }), { status: 201 });
  };
  try {
    assert.deepEqual(await api('/helpdesk/tickets', { title: 'Example' }, 'retry-key'), {
      id: 'saved',
    });
    assert.equal(request.path, '/api/v1/helpdesk/tickets');
    assert.equal(request.options.credentials, 'same-origin');
    assert.equal(request.options.headers['Idempotency-Key'], 'retry-key');
    assert.equal(request.options.headers.Authorization, undefined);
  } finally {
    globalThis.fetch = original;
  }
});

test('authorization and server failures do not become empty successful records', async () => {
  const original = globalThis.fetch;
  try {
    for (const status of [401, 403, 500]) {
      globalThis.fetch = async () =>
        new globalThis.Response('private internal database error', { status });
      await assert.rejects(
        api('/crm/contacts'),
        (error) =>
          error instanceof ApiError &&
          error.status === status &&
          !error.message.includes('database'),
      );
    }
  } finally {
    globalThis.fetch = original;
  }
});

test('Azerbaijani conflicts translate for display and retain the underlying reason', async () => {
  const original = globalThis.fetch;
  const detail = 'Enter a reading higher than the current odometer.';
  globalThis.document = { documentElement: { lang: 'az' } };
  globalThis.fetch = async () =>
    new globalThis.Response(JSON.stringify({ detail }), { status: 409 });
  try {
    await assert.rejects(
      api('/fleet/vehicles/example/odometer'),
      (error) =>
        error instanceof ApiError &&
        error.detail === detail &&
        error.message === 'Cari yürüş göstəricisindən daha böyük ədəd daxil edin.',
    );
  } finally {
    globalThis.fetch = original;
    delete globalThis.document;
  }
});
