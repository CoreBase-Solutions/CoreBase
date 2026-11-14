/** Explicit, opt-in checks against the dedicated local development workspace.
 * Uses the frontend's actual API helper over HTTP. This is not a browser test.
 */
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import process from 'node:process';
import { URL } from 'node:url';
import { api, ApiError } from '../src/api.ts';
import { mayCreate, recordQuery } from '../src/features.ts';

const loginFile = new URL('../../../.data/local/login.json', import.meta.url);
const credentials = JSON.parse(await readFile(loginFile, 'utf8'));
const base = new URL(credentials.url);
assert.equal(base.hostname, '127.0.0.1', 'Only the loopback development workspace may be tested');
assert.equal(base.protocol, 'http:');
assert.equal(credentials.workspace, 'corebase-local');

const realFetch = globalThis.fetch;
let cookie = '';
const requests = [];
// Node has no browser cookie jar. This adapter supplies that one browser
// behavior while the shipped frontend API helper sends all actual requests.
globalThis.fetch = async (path, options = {}) => {
  const headers = new globalThis.Headers(options.headers);
  if (cookie) headers.set('Cookie', cookie);
  const response = await realFetch(new URL(String(path), base), { ...options, headers });
  for (const value of response.headers.getSetCookie()) {
    if (value.startsWith('corebase_session=')) {
      cookie = value.split(';')[0];
      if (options.method === 'POST' && String(path).endsWith('/auth/login')) {
        assert.match(value, /HttpOnly/i);
        assert.match(value, /SameSite=lax/i);
      }
    }
  }
  requests.push({ path: String(path), method: options.method ?? 'GET', status: response.status });
  return response;
};

const checks = [];
const created = {};
let restoreCRM = false;
let restrictedId;
const login = () =>
  api('/auth/login', {
    tenant_slug: credentials.workspace,
    email: credentials.email,
    password: credentials.password,
  });
const denied = (request, status) =>
  assert.rejects(request, (error) => error instanceof ApiError && error.status === status);

try {
  const page = await realFetch(new URL('/app/', base));
  assert.equal(page.status, 200);
  const html = await page.text();
  const asset = html.match(/<script[^>]*src="([^"]+)"/);
  assert.ok(asset);
  assert.equal((await realFetch(new URL(asset[1], base))).status, 200);
  checks.push('Built frontend and JavaScript served by the native backend');

  await login();
  const me = await api('/auth/me');
  const scope = await api('/workspace');
  assert.ok(['crm', 'helpdesk', 'projects'].every((name) => scope.modules.includes(name)));
  assert.equal(mayCreate('crm', 'Contacts', scope.permissions), true);
  assert.equal(mayCreate('crm', 'Companies', scope.permissions), true);
  assert.equal(mayCreate('helpdesk', 'Customers', scope.permissions), true);
  assert.equal(mayCreate('helpdesk', 'Tickets', scope.permissions), true);
  checks.push('Cookie sign-in and effective module/write permissions');
  assert.equal((await api('/ready')).status, 'ready');
  const crmSummary = await api('/crm/summary');
  const helpdeskSummary = await api('/helpdesk/summary');
  assert.ok(Number.isInteger(crmSummary.contacts));
  assert.ok(Number.isInteger(helpdeskSummary.tickets));
  checks.push('Database readiness and module-owned complete-record summaries');

  const companies = await api('/companies?limit=50');
  const parties = await api('/foundation/parties?limit=50');
  const customer = parties.find((p) => p.name === 'Local Test Customer');
  assert.ok(customer);
  assert.ok(companies.length);
  const stamp = randomUUID().slice(0, 8);
  const person = await api('/foundation/parties', {
    party_kind: 'person',
    name: `Live check contact ${stamp}`,
  });
  const contact = await api('/crm/contacts', {
    display_name: person.name,
    party_id: person.id,
    account_party_id: customer.id,
  });
  assert.ok((await api('/crm/contacts?limit=200')).some((row) => row.id === contact.id));
  created.contact_id = contact.id;
  checks.push('Create and reload a CRM contact using the frontend API helper');

  const deal = await api('/crm/deals', {
    title: `Live check deal ${stamp}`,
    party_id: customer.id,
    expected_value: '1234.560000',
    currency: 'AZN',
  });
  const storedDeal = (await api('/crm/deals?limit=200')).find((row) => row.id === deal.id);
  assert.ok(storedDeal);
  assert.match(storedDeal.expected_value, /^1234\.56(?:0*)$/);
  created.deal_id = deal.id;
  checks.push('Create and reload a deal with exact-decimal monetary values');
  await api(`/crm/deals/${deal.id}/stage`, { stage: 'proposal' });
  assert.equal((await api(`/crm/deals/${deal.id}`)).stage, 'proposal');
  const note = await api('/crm/activities', {
    subject_type: 'deal',
    subject_id: deal.id,
    subject_title: deal.title,
    kind: 'call',
    body: 'Discussed the proposal during live verification.',
  });
  assert.ok(
    (await api(`/crm/activities?subject_type=deal&subject_id=${deal.id}&limit=50`)).some(
      (row) => row.id === note.id,
    ),
  );
  await api(`/crm/deals/${deal.id}/close`, { outcome: 'won' });
  assert.equal((await api(`/crm/deals/${deal.id}`)).status, 'won');
  await denied(api(`/crm/deals/${deal.id}/stage`, { stage: 'new' }), 409);
  checks.push('Deal stages, record-scoped activity history, closing and closed-state protection');

  const payload = {
    company_id: companies[0].id,
    customer_party_id: customer.id,
    title: `Live check ticket ${stamp}`,
    description: 'Persistent local API integration check.',
    priority: 'medium',
    source_channel: 'web',
  };
  const key = randomUUID();
  const ticket = await api('/helpdesk/tickets', payload, key);
  const replay = await api('/helpdesk/tickets', payload, key);
  assert.equal(ticket.id, replay.id);
  assert.equal(
    (await api('/helpdesk/tickets?limit=200')).filter((row) => row.id === ticket.id).length,
    1,
  );
  await denied(api('/helpdesk/tickets', { ...payload, priority: 'invalid' }, randomUUID()), 422);
  created.ticket_id = ticket.id;
  checks.push('Create/reload ticket, retry without duplicates, reject invalid form fields');
  await api(
    `/helpdesk/tickets/${ticket.id}`,
    { title: `${payload.title} updated`, priority: 'high' },
    undefined,
    'PATCH',
  );
  await api(`/helpdesk/tickets/${ticket.id}/assign`, {
    assigned_user_id: me.user_id,
    assigned_team_id: null,
  });
  const detail = await api(`/helpdesk/tickets/${ticket.id}`);
  assert.equal(detail.priority, 'high');
  assert.equal(detail.assigned_user_id, me.user_id);
  assert.equal(detail.title, `${payload.title} updated`);
  await api(`/helpdesk/tickets/${ticket.id}/transition`, { to_status: 'in_progress' });
  const reply = await api(`/helpdesk/tickets/${ticket.id}/messages`, {
    message_type: 'agent-reply',
    body: 'Investigated the request.',
  });
  const internal = await api(`/helpdesk/tickets/${ticket.id}/messages`, {
    message_type: 'internal-note',
    body: 'Internal verification note.',
  });
  const messages = await api(`/helpdesk/tickets/${ticket.id}/messages`);
  assert.ok(messages.some((row) => row.id === reply.id));
  assert.ok(messages.some((row) => row.id === internal.id));
  await api(`/helpdesk/tickets/${ticket.id}/transition`, {
    to_status: 'resolved',
    resolution_summary: 'Verified the complete workflow.',
  });
  assert.equal((await api(`/helpdesk/tickets/${ticket.id}`)).status, 'resolved');
  await denied(api(`/helpdesk/tickets/${ticket.id}/transition`, { to_status: 'in_progress' }), 409);
  await api(`/helpdesk/tickets/${ticket.id}/reopen`, { reason: 'Verify the reopen workflow.' });
  assert.equal((await api(`/helpdesk/tickets/${ticket.id}`)).status, 'in_progress');
  checks.push(
    'Ticket metadata, assignment, public/internal messages, resolution and illegal transition denial',
  );
  const project = await api('/projects/projects', { name: `Live project ${stamp}` }, randomUUID());
  const taskPayload = {
    project_id: project.id,
    title: `Live task ${stamp}`,
    assignee_user_id: me.user_id,
    due_date: '2020-01-01',
    priority: 'high',
  };
  const taskKey = randomUUID();
  const task = await api('/projects/tasks', taskPayload, taskKey);
  assert.equal((await api('/projects/tasks', taskPayload, taskKey)).id, task.id);
  assert.ok(
    (await api('/projects/tasks?mine=true&overdue=true')).some((row) => row.id === task.id),
  );
  await denied(
    api(
      `/projects/projects/${project.id}`,
      { version: project.version, status: 'completed' },
      undefined,
      'PATCH',
    ),
    409,
  );
  const updatedTask = await api(
    `/projects/tasks/${task.id}`,
    { version: task.version, status: 'in_progress' },
    undefined,
    'PATCH',
  );
  await denied(
    api(
      `/projects/tasks/${task.id}`,
      { version: task.version, status: 'done' },
      undefined,
      'PATCH',
    ),
    409,
  );
  await api(`/projects/tasks/${task.id}/comments`, {
    body: 'Verified via the shipped API helper.',
  });
  assert.equal((await api(`/projects/tasks/${task.id}/comments`)).length, 1);
  for (const [kind, record] of [
    ['deal', deal],
    ['ticket', ticket],
  ]) {
    await api(`/projects/tasks/${task.id}/links`, { kind, reference_id: record.id });
  }
  assert.equal((await api(`/projects/tasks/${task.id}/links`)).length, 2);
  await api(
    `/projects/tasks/${task.id}`,
    { version: updatedTask.version, status: 'done' },
    undefined,
    'PATCH',
  );
  await api(
    `/projects/projects/${project.id}`,
    { version: project.version, status: 'completed' },
    undefined,
    'PATCH',
  );
  await denied(
    api('/projects/tasks', { ...taskPayload, title: 'Blocked after completion' }, randomUUID()),
    409,
  );
  created.project_id = project.id;
  created.task_id = task.id;
  checks.push(
    'Projects create/retry, My tasks, overdue, conflicts, comments, CRM/Helpdesk links and completion guards',
  );
  const email = await api(`/foundation/parties/${customer.id}/contact-points`, {
    kind: 'email',
    value: `customer-${stamp}@example.test`,
  });
  assert.ok(
    (await api(`/foundation/parties/${customer.id}/contact-points`)).some(
      (row) => row.id === email.id,
    ),
  );
  for (const [path, expected] of [
    [`/crm/contacts?related_party_id=${customer.id}`, contact.id],
    [`/crm/deals?party_id=${customer.id}`, deal.id],
    [`/helpdesk/tickets?customer_party_id=${customer.id}`, ticket.id],
  ]) {
    assert.ok((await api(`${path}&limit=200`)).some((row) => row.id === expected));
    const absent = path.replace(customer.id, randomUUID());
    assert.deepEqual(await api(`${absent}&limit=25`), []);
  }
  checks.push(
    'Shared customer contact details and exact related-record filters across CRM and Helpdesk',
  );
  for (const [path, filters, expected] of [
    ['/crm/contacts', { q: stamp.toUpperCase(), active: 'true' }, contact.id],
    ['/crm/deals', { q: stamp.toUpperCase(), status: 'won', stage: 'proposal' }, deal.id],
    [
      '/helpdesk/tickets',
      {
        q: stamp.toUpperCase(),
        status: 'in_progress',
        priority: 'high',
        assigned_user_id: me.user_id,
      },
      ticket.id,
    ],
    [
      '/foundation/parties',
      { q: stamp.toUpperCase(), party_kind: 'person', active: 'true' },
      person.id,
    ],
  ]) {
    assert.deepEqual(
      (await api(recordQuery(path, filters, 0))).map((r) => r.id),
      [expected],
    );
    assert.deepEqual(await api(recordQuery(path, filters, 1)), []);
    assert.deepEqual(await api(recordQuery(path, { ...filters, q: `${stamp}%_` }, 0)), []);
  }
  assert.deepEqual(
    await api(recordQuery('/helpdesk/tickets', { q: stamp, unassigned: 'true' }, 0)),
    [],
  );
  checks.push(
    'Server search, literal special characters, composed filters, assignment and pagination',
  );

  const restrictedPassword = randomUUID();
  const importRows = [
    {
      name: `Release import ${stamp}`,
      party_kind: 'organization',
      email: `${stamp}@example.test`,
      phone: '123',
    },
  ];
  const importKey = randomUUID();
  const imported = await api('/foundation/parties/import', { rows: importRows }, importKey);
  assert.equal(imported.count, 1);
  assert.deepEqual(
    await api('/foundation/parties/import', { rows: importRows }, importKey),
    imported,
  );
  await denied(
    api(
      '/foundation/parties/import',
      { rows: [{ ...importRows[0], name: 'Different file' }] },
      importKey,
    ),
    409,
  );
  checks.push('Atomic customer import and durable retry protection');
  const restrictedEmail = `live-check-${stamp}@corebase.local`;
  const restricted = await api('/users', {
    email: restrictedEmail,
    display_name: `Live check restricted ${stamp}`,
    password: restrictedPassword,
  });
  restrictedId = restricted.id;
  await api('/auth/logout', {});
  await api('/auth/login', {
    tenant_slug: credentials.workspace,
    email: restrictedEmail,
    password: restrictedPassword,
  });
  const restrictedScope = await api('/workspace');
  assert.deepEqual(restrictedScope.modules, []);
  assert.equal(mayCreate('crm', 'Contacts', restrictedScope.permissions), false);
  await denied(api('/crm/contacts'), 403);
  await denied(api('/crm/summary'), 403);
  await denied(api(`/crm/deals/${deal.id}/stage`, { stage: 'new' }), 403);
  await denied(
    api(`/helpdesk/tickets/${ticket.id}/messages`, {
      message_type: 'internal-note',
      body: 'Denied',
    }),
    403,
  );
  await denied(api('/helpdesk/tickets', payload, randomUUID()), 403);
  checks.push('Unassigned user cannot see modules, read CRM, or create tickets');

  await api('/auth/logout', {});
  await login();
  const catalog = await api('/users/permissions');
  assert.ok(catalog.includes('corebase.users.read'));
  const teamRole = await api('/users/roles', {
    name: `Live check reader ${stamp}`,
    description: 'Local verification role',
    permissions: ['corebase.users.read'],
  });
  assert.deepEqual((await api(`/users/roles/${teamRole.id}/permissions`)).permissions, [
    'corebase.users.read',
  ]);
  const grant = { user_id: restrictedId, role_id: teamRole.id };
  await api('/users/roles/assign', grant);
  assert.ok((await api(`/users/${restrictedId}/roles`)).some((r) => r.id === teamRole.id));
  await api('/auth/logout', {});
  await api('/auth/login', {
    tenant_slug: credentials.workspace,
    email: restrictedEmail,
    password: restrictedPassword,
  });
  assert.ok(Array.isArray(await api('/users')));
  const restrictedSession = cookie;
  await denied(
    api('/users/roles', { name: 'Escalate', permissions: ['corebase.roles.manage'] }),
    403,
  );
  await login();
  await api('/users/roles/revoke', grant);
  assert.deepEqual(await api(`/users/${restrictedId}/roles`), []);
  assert.equal(
    (await realFetch(new URL('/api/v1/users', base), { headers: { Cookie: restrictedSession } }))
      .status,
    403,
  );
  await api(`/users/${restrictedId}/disable`, {});
  await api(`/users/${restrictedId}/enable`, {});
  await api(`/users/${restrictedId}/disable`, {});
  await denied(api(`/users/${me.user_id}/disable`, {}), 409);
  checks.push(
    'Team role creation, permission preview, assignment/revocation, account lifecycle and self-disable protection',
  );
  restrictedId = undefined;
  await api('/modules/disable', { module: 'corebase.crm' });
  restoreCRM = true;
  assert.deepEqual(
    (await api('/workspace')).modules.sort(),
    scope.modules.filter((name) => name !== 'crm').sort(),
  );
  await denied(api('/crm/contacts'), 403);
  assert.ok(Array.isArray(await api('/helpdesk/tickets')));
  await api('/modules/enable', { module: 'corebase.crm' });
  restoreCRM = false;
  checks.push('Disabling CRM blocks its API while Helpdesk continues independently');

  const reloaded = await api('/workspace');
  assert.ok(reloaded.modules.includes('crm'));
  await api('/auth/logout', {});
  await denied(api('/auth/me'), 401);
  checks.push('Logout revokes the live session');

  const evidence = {
    verified_at: new Date().toISOString(),
    kind: 'real HTTP/API, not browser UI',
    user_id: me.user_id,
    checks,
    created,
    requests,
  };
  await writeFile(
    new URL('../../../.data/local/verification.json', import.meta.url),
    JSON.stringify(evidence, null, 2),
  );
  for (const check of checks) process.stdout.write(`PASS: ${check}\n`);
} finally {
  if (restoreCRM || restrictedId) {
    await login();
    if (restoreCRM) await api('/modules/enable', { module: 'corebase.crm' });
    if (restrictedId) await api(`/users/${restrictedId}/disable`, {});
    await api('/auth/logout', {});
  }
  globalThis.fetch = realFetch;
}
