import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

// This checks component rendering, not browser layout. No browser automation
// or external service is used, and no real business records are written.
globalThis.location = { search: '?preview=1', pathname: '/app/' };
const server = await createServer({
  root: fileURLToPath(new globalThis.URL('../', import.meta.url)),
  server: { middlewareMode: true },
  appType: 'custom',
});
after(async () => {
  await server.close();
  delete globalThis.location;
});
const { default: App } = await server.ssrLoadModule('/src/App.tsx');
test('Projects workspace exposes creation only with all required grants', async () => {
  const { ProjectsWorkspace } = await server.ssrLoadModule('/src/projects.tsx');
  const user = {
    user_id: 'local',
    display_name: 'Local',
    email: 'local@example.test',
    tenant_id: 'test',
  };
  const render = (permissions) =>
    renderToStaticMarkup(
      React.createElement(ProjectsWorkspace, {
        user,
        workspace: { modules: ['projects'], permissions },
      }),
    );
  const readonly = render(['corebase.projects.project.read', 'corebase.projects.task.read']);
  assert.ok(!readonly.includes('New project'));
  assert.ok(!readonly.includes('New task'));
  const manager = render([
    'corebase.projects.project.read',
    'corebase.projects.project.manage',
    'corebase.projects.task.read',
    'corebase.projects.task.manage',
  ]);
  assert.ok(manager.includes('New project'));
  assert.ok(manager.includes('New task'));
  const taskOnly = render(['corebase.projects.task.read', 'corebase.projects.task.manage']);
  assert.ok(!taskOnly.includes('New task'));
  assert.ok(taskOnly.includes('Your role does not include access'));
});
for (const [path, title, content] of [
  ['', 'Welcome back, Admin', 'Select a module'],
  ['crm', 'CRM', 'Sales Pipeline Stages'],
  ['helpdesk', 'Helpdesk', 'Tickets by Category'],
  ['hr', 'HR', 'Department Breakdown'],
  ['dashboard', 'DashBoard', 'Revenue &amp; Growth'],
  ['automation', 'Message Automation', 'Engagement by Channel'],
]) {
  test(`reference screen renders: ${path || 'workspace'}`, () => {
    globalThis.location.pathname = `/app/${path}`;
    const html = renderToStaticMarkup(React.createElement(App));
    assert.ok(html.includes(title));
    assert.ok(html.includes(content));
    assert.ok(html.includes('Design preview'));
    assert.ok(html.includes('Sample data'));
  });
}
test('record content is escaped rather than interpreted as HTML', async () => {
  const { Records } = await server.ssrLoadModule('/src/components.tsx');
  const html = renderToStaticMarkup(
    React.createElement(Records, {
      title: 'Contacts',
      rows: [{ id: '1', display_name: '<script>example</script>' }],
      onAdd: () => {},
      canCreate: false,
      previewMode: true,
    }),
  );
  assert.ok(html.includes('&lt;script&gt;example&lt;/script&gt;'));
  assert.ok(!html.includes('<script>example</script>'));
});

test('encoded slashes in module tabs survive a direct page load', () => {
  globalThis.location.pathname = '/app/crm/Deals%20%2F%20Pipeline';
  const html = renderToStaticMarkup(React.createElement(App));
  assert.ok(html.includes('aria-current="page">Deals / Pipeline'));
});

test('empty records offer creation only to writers', async () => {
  const { Records } = await server.ssrLoadModule('/src/components.tsx');
  const render = (canCreate) =>
    renderToStaticMarkup(
      React.createElement(Records, {
        title: 'Contacts',
        rows: [],
        onAdd: () => {},
        canCreate,
        previewMode: false,
      }),
    );
  assert.ok(render(true).includes('Add a contact'));
  assert.ok(!render(false).includes('Add a contact'));
});

test('work queue excludes completed records and does not invent totals', async () => {
  const { WorkSummary } = await server.ssrLoadModule('/src/workflows.tsx');
  const html = renderToStaticMarkup(
    React.createElement(WorkSummary, {
      module: 'crm',
      records: {
        'Deals / Pipeline': [
          { id: '1', title: 'Active proposal', status: 'open', stage: 'proposal' },
          { id: '2', title: 'Completed sale', status: 'won' },
        ],
      },
      onOpen: () => {},
    }),
  );
  assert.ok(html.includes('Active proposal'));
  assert.ok(!html.includes('Completed sale'));
  assert.ok(html.includes('loaded records'));
});

test('record workspace gates each write action by its own permission', async () => {
  const { RecordWorkspace } = await server.ssrLoadModule('/src/workflows.tsx');
  const render = (permissions) =>
    renderToStaticMarkup(
      React.createElement(RecordWorkspace, {
        section: 'Tickets',
        initial: { id: '1', title: 'Example', status: 'open', priority: 'medium' },
        permissions,
        userId: 'me',
        onChanged: () => {},
      }),
    );
  const reader = render(['corebase.helpdesk.ticket.read']);
  for (const action of ['Edit ticket', 'Assign to me', 'Update status', 'Add message'])
    assert.ok(!reader.includes(action));
  const writer = render(['corebase.helpdesk.ticket.write', 'corebase.helpdesk.message.write']);
  assert.ok(writer.includes('Edit ticket'));
  assert.ok(writer.includes('Public reply'));
  assert.ok(!writer.includes('Internal note'));
  assert.ok(!writer.includes('Assign to me'));
});

test('customer creation inside a business form requires the foundation grant', async () => {
  const { ActionDialog } = await server.ssrLoadModule('/src/components.tsx');
  const render = (permissions) =>
    renderToStaticMarkup(
      React.createElement(ActionDialog, {
        title: 'Create Deal',
        module: 'crm',
        previewMode: false,
        permissions,
        onClose: () => {},
        onSaved: () => {},
      }),
    );
  assert.ok(!render(['corebase.crm.deal.manage']).includes('Add a person or organization'));
  assert.ok(
    render(['corebase.foundation.parties.manage']).includes('Add a person or organization'),
  );
});

test('remote tables distinguish errors and filtered emptiness and avoid invented page totals', async () => {
  const { Records } = await server.ssrLoadModule('/src/components.tsx');
  const render = (error) =>
    renderToStaticMarkup(
      React.createElement(Records, {
        title: 'Tickets',
        rows: [],
        onAdd: () => {},
        canCreate: false,
        previewMode: false,
        remote: {
          query: 'Missing',
          onQuery: () => {},
          page: 2,
          onPage: () => {},
          hasNext: false,
          busy: false,
          error,
          filtered: true,
          onReset: () => {},
        },
      }),
    );
  assert.ok(render('').includes('No matching records'));
  assert.ok(render('').includes('Clear search and filters'));
  assert.ok(render('').includes('Page 3'));
  assert.ok(!render('').includes('Page 3 of'));
  assert.ok(render('Request denied').includes('Request denied'));
  assert.ok(!render('Request denied').includes('No matching records'));
});

test('team UI separates directory access, account management and role management', async () => {
  const { TeamPage } = await server.ssrLoadModule('/src/team.tsx');
  const render = (permissions) =>
    renderToStaticMarkup(
      React.createElement(TeamPage, {
        permissions,
        user: { user_id: 'me', tenant_id: 't', email: 'me@example.test', display_name: 'Me' },
      }),
    );
  assert.ok(!render([]).includes('>Add teammate</button>'));
  assert.ok(!render(['corebase.users.read']).includes('Create role'));
  assert.ok(!render(['corebase.users.read']).includes('>Add teammate</button>'));
  assert.ok(render(['corebase.users.manage']).includes('>Add teammate</button>'));
  assert.ok(!render(['corebase.users.manage']).includes('Create role'));
  assert.ok(render(['corebase.roles.manage']).includes('Create role'));
});
