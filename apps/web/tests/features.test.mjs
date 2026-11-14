import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  mayCreate,
  mayQuickAction,
  customerCollections,
  recordQuery,
  mayAdminister,
  roleTemplates,
} from '../src/features.ts';

test('read access never exposes a write affordance', () => {
  assert.equal(mayCreate('crm', 'Contacts', ['corebase.crm.contact.read']), false);
  assert.equal(mayQuickAction('crm', 0, ['corebase.crm.contact.read']), false);
  assert.equal(mayCreate('helpdesk', 'Tickets', ['corebase.helpdesk.ticket.read']), false);
  assert.equal(mayQuickAction('helpdesk', 1, ['corebase.helpdesk.ticket.read']), true);
});

test('team entry and role starters respect exact permission boundaries', () => {
  assert.equal(mayAdminister(['corebase.crm.contact.manage']), false);
  assert.equal(mayAdminister(['corebase.users.read']), true);
  assert.deepEqual(roleTemplates(['corebase.helpdesk.ticket.read']), []);
  const keys = [
    'corebase.foundation.parties.read',
    'corebase.crm.contact.read',
    'corebase.crm.deal.read',
    'corebase.crm.activity.read',
  ];
  assert.deepEqual(
    roleTemplates(keys).map((t) => t.name),
    ['CRM viewer'],
  );
  assert.ok(
    roleTemplates(keys).every((t) =>
      t.permissions.every(
        (p) => !p.startsWith('corebase.roles.') && !p.startsWith('corebase.users.'),
      ),
    ),
  );
});

test('server queries encode literal search and use an overlapping lookahead row', () => {
  const query = recordQuery(
    '/crm/deals',
    { q: '50%_ & status=won', status: 'open', newest: 'false', stage: '' },
    2,
  );
  const params = new globalThis.URLSearchParams(query.split('?')[1]);
  assert.equal(params.get('q'), '50%_ & status=won');
  assert.equal(params.get('status'), 'open');
  assert.equal(params.get('limit'), '26');
  assert.equal(params.get('offset'), '50');
  assert.equal(params.has('stage'), false);
  assert.equal(params.get('newest'), 'false');
});

test('helpdesk role starter includes company lookup required for ticket creation', () => {
  const agent = [
    'corebase.tenancy.read',
    'corebase.foundation.parties.read',
    'corebase.helpdesk.ticket.read',
    'corebase.helpdesk.ticket.write',
    'corebase.helpdesk.transition.write',
    'corebase.helpdesk.assignment.write',
    'corebase.helpdesk.message.write',
  ];
  assert.deepEqual(
    roleTemplates(agent).map((t) => t.name),
    ['Helpdesk agent'],
  );
  assert.deepEqual(roleTemplates(agent.filter((p) => p !== 'corebase.tenancy.read')), []);
});

test('customer sections require both an active module and the exact read grant', () => {
  const permissions = [
    'corebase.crm.contact.read',
    'corebase.crm.deal.read',
    'corebase.helpdesk.ticket.read',
  ];
  assert.deepEqual(customerCollections([], permissions, 'id'), []);
  assert.deepEqual(customerCollections(['crm', 'helpdesk'], [], 'id'), []);
  assert.deepEqual(
    customerCollections(['helpdesk'], permissions, 'id').map((s) => s.title),
    ['Tickets'],
  );
  assert.deepEqual(
    customerCollections(['crm'], ['corebase.crm.contact.read'], 'id').map((s) => s.title),
    ['Contacts'],
  );
  assert.equal(mayCreate('helpdesk', 'Customers', ['corebase.helpdesk.ticket.write']), false);
  assert.equal(mayCreate('helpdesk', 'Customers', ['corebase.foundation.parties.manage']), true);
});
test('module permissions do not grant access to sibling actions or unfinished APIs', () => {
  assert.equal(mayCreate('crm', 'Contacts', ['corebase.crm.contact.manage']), true);
  assert.equal(mayCreate('crm', 'Deals / Pipeline', ['corebase.crm.contact.manage']), false);
  assert.equal(mayQuickAction('crm', 2, ['corebase.crm.activity.manage']), false);
  assert.equal(mayQuickAction('hr', 0, ['*']), false);
});
