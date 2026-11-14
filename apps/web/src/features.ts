// UI affordances use the same exact permissions as the backend. They never
// replace the API's authorization checks.
export function mayAdminister(permissions: readonly string[]) {
  return [
    'corebase.users.read',
    'corebase.users.manage',
    'corebase.roles.read',
    'corebase.roles.manage',
  ].some((key) => permissions.includes(key));
}

export function roleTemplates(permissions: readonly string[]) {
  return [
    {
      name: 'Projects member',
      permissions: [
        'corebase.projects.project.read',
        'corebase.projects.task.read',
        'corebase.projects.task.manage',
        'corebase.projects.task.comment',
      ],
    },
    {
      name: 'Projects manager',
      permissions: [
        'corebase.projects.project.read',
        'corebase.projects.project.manage',
        'corebase.projects.task.read',
        'corebase.projects.task.manage',
        'corebase.projects.task.comment',
      ],
    },
    {
      name: 'CRM viewer',
      permissions: [
        'corebase.foundation.parties.read',
        'corebase.crm.contact.read',
        'corebase.crm.deal.read',
        'corebase.crm.activity.read',
      ],
    },
    {
      name: 'Helpdesk agent',
      permissions: [
        'corebase.tenancy.read',
        'corebase.foundation.parties.read',
        'corebase.helpdesk.ticket.read',
        'corebase.helpdesk.ticket.write',
        'corebase.helpdesk.transition.write',
        'corebase.helpdesk.assignment.write',
        'corebase.helpdesk.message.write',
      ],
    },
  ].filter((template) => template.permissions.every((key) => permissions.includes(key)));
}
export const collectionPermissions: Record<string, string> = {
  '/crm/contacts': 'corebase.crm.contact.read',
  '/crm/deals': 'corebase.crm.deal.read',
  '/crm/activities': 'corebase.crm.activity.read',
  '/foundation/parties': 'corebase.foundation.parties.read',
  '/helpdesk/tickets': 'corebase.helpdesk.ticket.read',
  '/sales/orders': 'corebase.sales.order.read',
  '/sales/quotes': 'corebase.sales.quote.read',
  '/purchase/orders': 'corebase.purchase.order.read',
  '/purchase/vendors': 'corebase.purchase.vendor.read',
  '/inventory/products': 'corebase.inventory.catalog.read',
  '/inventory/warehouses': 'corebase.inventory.warehouse.read',
  '/accounting/accounts': 'corebase.accounting.accounts.read',
  '/accounting/journals': 'corebase.accounting.journals.read',
};

export function mayCreate(module: string, section: string, permissions: readonly string[]) {
  if (
    (module === 'crm' && section === 'Companies') ||
    (module === 'helpdesk' && section === 'Customers')
  )
    return permissions.includes('corebase.foundation.parties.manage');
  const permission =
    module === 'crm'
      ? section === 'Contacts'
        ? 'corebase.crm.contact.manage'
        : section === 'Deals / Pipeline'
          ? 'corebase.crm.deal.manage'
          : null
      : module === 'helpdesk' && section === 'Tickets'
        ? 'corebase.helpdesk.ticket.write'
        : null;
  return permission !== null && permissions.includes(permission);
}

export function mayQuickAction(module: string, index: number, permissions: readonly string[]) {
  if (module === 'crm')
    return (
      index < 2 && mayCreate(module, index === 0 ? 'Contacts' : 'Deals / Pipeline', permissions)
    );
  if (module === 'helpdesk')
    return index === 0
      ? mayCreate(module, 'Tickets', permissions)
      : index === 1 && permissions.includes('corebase.helpdesk.ticket.read');
  if (module === 'dashboard' && index === 1) return permissions.includes('corebase.users.manage');
  return module === 'dashboard' ? index === 0 : !['hr', 'automation'].includes(module);
}

export function customerCollections(
  modules: readonly string[],
  permissions: readonly string[],
  partyId: string,
) {
  const id = encodeURIComponent(partyId);
  return [
    {
      module: 'crm',
      permission: 'corebase.crm.contact.read',
      title: 'Contacts',
      path: `/crm/contacts?related_party_id=${id}`,
    },
    {
      module: 'crm',
      permission: 'corebase.crm.deal.read',
      title: 'Deals / Pipeline',
      path: `/crm/deals?party_id=${id}`,
    },
    {
      module: 'helpdesk',
      permission: 'corebase.helpdesk.ticket.read',
      title: 'Tickets',
      path: `/helpdesk/tickets?customer_party_id=${id}`,
    },
  ]
    .filter((source) => modules.includes(source.module) && permissions.includes(source.permission))
    .map(({ title, path }) => ({ title, path }));
}

export function recordQuery(path: string, filters: Record<string, string>, page: number) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
  params.set('limit', '26');
  params.set('offset', String(Math.max(0, page) * 25));
  return `${path}?${params}`;
}
