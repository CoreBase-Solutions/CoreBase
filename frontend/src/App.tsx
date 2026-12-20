import {
  IconActivity,
  IconAdjustments,
  IconBook,
  IconBox,
  IconBriefcase,
  IconBuilding,
  IconBuildingCommunity,
  IconBuildingWarehouse,
  IconCash,
  IconChalkboard,
  IconChecklist,
  IconClockDollar,
  IconFileDescription,
  IconFileInvoice,
  IconHistory,
  IconKey,
  IconLayoutDashboard,
  IconListDetails,
  IconPackage,
  IconReceipt,
  IconReceiptTax,
  IconReportAnalytics,
  IconScale,
  IconSchool,
  IconSettings,
  IconShieldCheck,
  IconShieldLock,
  IconShoppingCart,
  IconTag,
  IconTruck,
  IconUpload,
  IconUserCircle,
  IconUsers,
  IconWorld,
} from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Suspense, lazy, useEffect, useState } from 'react';
import { api } from './api/client';
import { LoginPage } from './modules/auth/LoginPage';
import { AppShell } from './theme/AppShell';
import type { NavModule } from './theme/AppShell';

const OverviewPage = lazy(() =>
  import('./modules/core/OverviewPage').then((m) => ({ default: m.OverviewPage })),
);
const PartiesPage = lazy(() =>
  import('./modules/core/PartiesPage').then((m) => ({ default: m.PartiesPage })),
);
const CompaniesPage = lazy(() =>
  import('./modules/core/CompaniesPage').then((m) => ({ default: m.CompaniesPage })),
);
const ApprovalsPage = lazy(() =>
  import('./modules/core/ApprovalsPage').then((m) => ({ default: m.ApprovalsPage })),
);
const DataImportPage = lazy(() =>
  import('./modules/core/DataImportPage').then((m) => ({ default: m.DataImportPage })),
);
const SettingsPage = lazy(() =>
  import('./modules/core/SettingsPage').then((m) => ({ default: m.SettingsPage })),
);
const TeamPage = lazy(() =>
  import('./modules/core/TeamPage').then((m) => ({ default: m.TeamPage })),
);
const AuditLogPage = lazy(() =>
  import('./modules/core/AuditLogPage').then((m) => ({ default: m.AuditLogPage })),
);
const LicensePage = lazy(() =>
  import('./modules/core/LicensePage').then((m) => ({ default: m.LicensePage })),
);

const DealsPage = lazy(() =>
  import('./modules/crm/DealsPage').then((m) => ({ default: m.DealsPage })),
);
const CustomersPage = lazy(() =>
  import('./modules/crm/CustomersPage').then((m) => ({ default: m.CustomersPage })),
);
const ActivitiesPage = lazy(() =>
  import('./modules/crm/ActivitiesPage').then((m) => ({ default: m.ActivitiesPage })),
);

const QuotationsPage = lazy(() =>
  import('./modules/sales/QuotationsPage').then((m) => ({ default: m.QuotationsPage })),
);
const OrdersPage = lazy(() =>
  import('./modules/sales/OrdersPage').then((m) => ({ default: m.OrdersPage })),
);
const PriceListPage = lazy(() =>
  import('./modules/sales/PriceListPage').then((m) => ({ default: m.PriceListPage })),
);

const InvoicesPage = lazy(() =>
  import('./modules/invoicing/InvoicesPage').then((m) => ({ default: m.InvoicesPage })),
);
const PaymentsPage = lazy(() =>
  import('./modules/invoicing/PaymentsPage').then((m) => ({ default: m.PaymentsPage })),
);
const AgingPage = lazy(() =>
  import('./modules/invoicing/AgingPage').then((m) => ({ default: m.AgingPage })),
);

const StockPage = lazy(() =>
  import('./modules/inventory/StockPage').then((m) => ({ default: m.StockPage })),
);
const ProductsPage = lazy(() =>
  import('./modules/inventory/ProductsPage').then((m) => ({ default: m.ProductsPage })),
);
const WarehousesPage = lazy(() =>
  import('./modules/inventory/WarehousesPage').then((m) => ({ default: m.WarehousesPage })),
);
const MovementsPage = lazy(() =>
  import('./modules/inventory/MovementsPage').then((m) => ({ default: m.MovementsPage })),
);

const PurchaseOrdersPage = lazy(() =>
  import('./modules/purchase/PurchaseOrdersPage').then((m) => ({ default: m.PurchaseOrdersPage })),
);
const VendorBillsPage = lazy(() =>
  import('./modules/purchase/VendorBillsPage').then((m) => ({ default: m.VendorBillsPage })),
);
const VendorsPage = lazy(() =>
  import('./modules/purchase/VendorsPage').then((m) => ({ default: m.VendorsPage })),
);

const TrialBalancePage = lazy(() =>
  import('./modules/accounting/TrialBalancePage').then((m) => ({ default: m.TrialBalancePage })),
);
const FinancialStatementsPage = lazy(() =>
  import('./modules/accounting/FinancialStatementsPage').then((m) => ({
    default: m.FinancialStatementsPage,
  })),
);
const EntriesPage = lazy(() =>
  import('./modules/accounting/EntriesPage').then((m) => ({ default: m.EntriesPage })),
);
const AzTaxPage = lazy(() =>
  import('./modules/accounting/AzTaxPage').then((m) => ({ default: m.AzTaxPage })),
);
const AccountingSetupPage = lazy(() =>
  import('./modules/accounting/AccountingSetupPage').then((m) => ({
    default: m.AccountingSetupPage,
  })),
);

const StudentsPage = lazy(() =>
  import('./modules/education/StudentsPage').then((m) => ({ default: m.StudentsPage })),
);
const CoursesPage = lazy(() =>
  import('./modules/education/CoursesPage').then((m) => ({ default: m.CoursesPage })),
);
const UniversitiesPage = lazy(() =>
  import('./modules/education/UniversitiesPage').then((m) => ({ default: m.UniversitiesPage })),
);
const ApplicationsPage = lazy(() =>
  import('./modules/education/ApplicationsPage').then((m) => ({ default: m.ApplicationsPage })),
);

function parsePath(): { moduleId: string; tabId: string } {
  const parts = location.pathname.split('/').filter(Boolean);
  return {
    moduleId: parts[0] || 'workspace',
    tabId: parts[1] || 'overview',
  };
}

export function App() {
  const qc = useQueryClient();
  const [route, setRoute] = useState(parsePath);
  const [activeCompanyId, setActiveCompanyId] = useState<string | null>(null);

  useEffect(() => {
    const onPop = () => setRoute(parsePath());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  function navigate(moduleId: string, tabId: string) {
    history.pushState(null, '', `/${moduleId}/${tabId}`);
    setRoute({ moduleId, tabId });
  }

  const meQ = useQuery({
    queryKey: ['auth', 'me'],
    retry: false,
    queryFn: async () => {
      const { data, response } = await api.GET('/api/v1/auth/me');
      if (response.status === 401) return null;
      return data ?? null;
    },
  });

  const me = meQ.data ?? null;
  const permissions = me?.permissions ?? [];

  const companiesQ = useQuery({
    queryKey: ['companies', 'switcher'],
    enabled: Boolean(me && permissions.includes('core.company.read')),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/companies', {
        params: { query: { limit: 50 } },
      });
      if (error) throw error;
      return data.items;
    },
  });

  async function handleLogout() {
    await api.POST('/api/v1/auth/logout');
    qc.clear();
    await qc.invalidateQueries({ queryKey: ['auth', 'me'] });
  }

  if (meQ.isLoading) {
    return (
      <div className="h-full flex items-center justify-center bg-canvas text-sm text-ink-muted">
        Loading…
      </div>
    );
  }

  if (!me) {
    return <LoginPage onLoggedIn={() => void qc.invalidateQueries({ queryKey: ['auth', 'me'] })} />;
  }

  const companies = companiesQ.data ?? [];
  const effectiveCompanyId = activeCompanyId ?? companies[0]?.id ?? null;

  const workspaceTabs = [
    { id: 'overview', label: 'Overview', icon: <IconLayoutDashboard size={17} /> },
    ...(permissions.includes('core.party.read')
      ? [{ id: 'parties', label: 'Parties', icon: <IconUsers size={17} /> }]
      : []),
    ...(permissions.includes('core.company.read')
      ? [{ id: 'companies', label: 'Companies & Branches', icon: <IconBuilding size={17} /> }]
      : []),
    ...(permissions.includes('core.approval.read')
      ? [{ id: 'approvals', label: 'Approvals', icon: <IconChecklist size={17} /> }]
      : []),
    ...(permissions.includes('core.party.write') || permissions.includes('inventory.product.write')
      ? [{ id: 'imports', label: 'Data Import', icon: <IconUpload size={17} /> }]
      : []),
  ];

  const crmTabs = [
    ...(permissions.includes('crm.deal.read')
      ? [{ id: 'deals', label: 'Deals', icon: <IconBriefcase size={17} /> }]
      : []),
    ...(permissions.includes('core.party.read') && permissions.includes('crm.deal.read')
      ? [{ id: 'customers', label: 'Customers', icon: <IconUsers size={17} /> }]
      : []),
    ...(permissions.includes('crm.deal.read')
      ? [{ id: 'activities', label: 'Activities', icon: <IconActivity size={17} /> }]
      : []),
  ];

  const salesTabs = [
    ...(permissions.includes('sales.quote.read')
      ? [{ id: 'quotations', label: 'Quotations', icon: <IconFileDescription size={17} /> }]
      : []),
    ...(permissions.includes('sales.order.read')
      ? [{ id: 'orders', label: 'Orders', icon: <IconShoppingCart size={17} /> }]
      : []),
    ...(permissions.includes('sales.price.read')
      ? [{ id: 'prices', label: 'Price List', icon: <IconTag size={17} /> }]
      : []),
  ];

  const invoicingTabs = permissions.includes('invoicing.invoice.read')
    ? [
        { id: 'invoices', label: 'Invoices', icon: <IconReceipt size={17} /> },
        { id: 'payments', label: 'Payments', icon: <IconCash size={17} /> },
        { id: 'aging', label: 'Receivables & Aging', icon: <IconClockDollar size={17} /> },
      ]
    : [];

  const inventoryTabs = [
    ...(permissions.includes('inventory.stock.read')
      ? [{ id: 'stock', label: 'Stock', icon: <IconPackage size={17} /> }]
      : []),
    ...(permissions.includes('inventory.product.read')
      ? [{ id: 'products', label: 'Products', icon: <IconBox size={17} /> }]
      : []),
    ...(permissions.includes('inventory.stock.read')
      ? [
          { id: 'warehouses', label: 'Warehouses', icon: <IconBuildingWarehouse size={17} /> },
          { id: 'movements', label: 'Movements', icon: <IconHistory size={17} /> },
        ]
      : []),
  ];

  const purchaseTabs = [
    ...(permissions.includes('purchase.order.read')
      ? [{ id: 'orders', label: 'Purchase Orders', icon: <IconTruck size={17} /> }]
      : []),
    ...(permissions.includes('purchase.bill.read')
      ? [{ id: 'bills', label: 'Vendor Bills', icon: <IconReceipt size={17} /> }]
      : []),
    ...(permissions.includes('core.party.read') && permissions.includes('purchase.order.read')
      ? [{ id: 'vendors', label: 'Vendors', icon: <IconUsers size={17} /> }]
      : []),
  ];

  const accountingTabs = [
    ...(permissions.includes('accounting.entry.read')
      ? [
          { id: 'trial-balance', label: 'Trial Balance', icon: <IconScale size={17} /> },
          {
            id: 'statements',
            label: 'Financial Statements',
            icon: <IconReportAnalytics size={17} />,
          },
          { id: 'entries', label: 'Journal Entries', icon: <IconListDetails size={17} /> },
          { id: 'az-tax', label: 'AZ Tax & VAT', icon: <IconReceiptTax size={17} /> },
        ]
      : []),
    ...(permissions.includes('accounting.setup.read')
      ? [{ id: 'setup', label: 'Accounting Setup', icon: <IconAdjustments size={17} /> }]
      : []),
  ];

  const educationTabs = [
    ...(permissions.includes('education.student.read')
      ? [{ id: 'students', label: 'Students', icon: <IconUsers size={17} /> }]
      : []),
    ...(permissions.includes('education.course.read')
      ? [{ id: 'courses', label: 'Courses & Groups', icon: <IconChalkboard size={17} /> }]
      : []),
    ...(permissions.includes('education.abroad.read')
      ? [
          { id: 'universities', label: 'Universities', icon: <IconBuildingCommunity size={17} /> },
          { id: 'applications', label: 'Applications', icon: <IconWorld size={17} /> },
        ]
      : []),
  ];

  const settingsTabs = [
    { id: 'account', label: 'Account', icon: <IconUserCircle size={17} /> },
    ...(permissions.includes('core.user.read')
      ? [{ id: 'team', label: 'Team & Roles', icon: <IconShieldLock size={17} /> }]
      : []),
    ...(permissions.includes('core.audit.read')
      ? [{ id: 'audit', label: 'Audit Log', icon: <IconShieldCheck size={17} /> }]
      : []),
    { id: 'license', label: 'System & License', icon: <IconKey size={17} /> },
  ];

  const modules: NavModule[] = [
    {
      id: 'workspace',
      label: 'Workspace',
      icon: <IconLayoutDashboard size={20} />,
      tabs: workspaceTabs,
    },
    ...(crmTabs.length > 0
      ? [{ id: 'crm', label: 'CRM', icon: <IconBriefcase size={20} />, tabs: crmTabs }]
      : []),
    ...(salesTabs.length > 0
      ? [{ id: 'sales', label: 'Sales', icon: <IconShoppingCart size={20} />, tabs: salesTabs }]
      : []),
    ...(invoicingTabs.length > 0
      ? [
          {
            id: 'invoicing',
            label: 'Invoicing',
            icon: <IconFileInvoice size={20} />,
            tabs: invoicingTabs,
          },
        ]
      : []),
    ...(inventoryTabs.length > 0
      ? [
          {
            id: 'inventory',
            label: 'Inventory',
            icon: <IconPackage size={20} />,
            tabs: inventoryTabs,
          },
        ]
      : []),
    ...(purchaseTabs.length > 0
      ? [{ id: 'purchase', label: 'Purchase', icon: <IconTruck size={20} />, tabs: purchaseTabs }]
      : []),
    ...(accountingTabs.length > 0
      ? [
          {
            id: 'accounting',
            label: 'Accounting',
            icon: <IconBook size={20} />,
            tabs: accountingTabs,
          },
        ]
      : []),
    ...(educationTabs.length > 0
      ? [
          {
            id: 'education',
            label: 'Education',
            icon: <IconSchool size={20} />,
            tabs: educationTabs,
          },
        ]
      : []),
    {
      id: 'settings',
      label: 'Settings',
      icon: <IconSettings size={20} />,
      tabs: settingsTabs,
    },
  ];

  function renderPage() {
    if (route.moduleId === 'crm' && crmTabs.length > 0) {
      if (route.tabId === 'customers') return <CustomersPage permissions={permissions} />;
      if (route.tabId === 'activities') return <ActivitiesPage permissions={permissions} />;
      return <DealsPage permissions={permissions} />;
    }
    if (route.moduleId === 'sales' && salesTabs.length > 0) {
      if (route.tabId === 'orders' && permissions.includes('sales.order.read')) {
        return (
          <OrdersPage
            permissions={permissions}
            onInvoiceCreated={() => navigate('invoicing', 'invoices')}
          />
        );
      }
      if (route.tabId === 'prices' && permissions.includes('sales.price.read')) {
        return <PriceListPage permissions={permissions} />;
      }
      return (
        <QuotationsPage
          permissions={permissions}
          activeCompanyId={effectiveCompanyId}
          onOrderCreated={() => navigate('sales', 'orders')}
        />
      );
    }
    if (route.moduleId === 'invoicing' && invoicingTabs.length > 0) {
      if (route.tabId === 'payments') return <PaymentsPage permissions={permissions} />;
      if (route.tabId === 'aging') return <AgingPage permissions={permissions} />;
      return <InvoicesPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
    }
    if (route.moduleId === 'inventory' && inventoryTabs.length > 0) {
      if (route.tabId === 'products' && permissions.includes('inventory.product.read')) {
        return <ProductsPage permissions={permissions} />;
      }
      if (route.tabId === 'warehouses' && permissions.includes('inventory.stock.read')) {
        return <WarehousesPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      }
      if (route.tabId === 'movements' && permissions.includes('inventory.stock.read')) {
        return <MovementsPage />;
      }
      return <StockPage permissions={permissions} />;
    }
    if (route.moduleId === 'purchase' && purchaseTabs.length > 0) {
      if (route.tabId === 'bills' && permissions.includes('purchase.bill.read')) {
        return <VendorBillsPage permissions={permissions} />;
      }
      if (route.tabId === 'vendors') return <VendorsPage permissions={permissions} />;
      return (
        <PurchaseOrdersPage
          permissions={permissions}
          activeCompanyId={effectiveCompanyId}
          onBillCreated={() => navigate('purchase', 'bills')}
        />
      );
    }
    if (route.moduleId === 'accounting' && accountingTabs.length > 0) {
      if (route.tabId === 'statements' && permissions.includes('accounting.entry.read')) {
        return <FinancialStatementsPage activeCompanyId={effectiveCompanyId} />;
      }
      if (route.tabId === 'entries' && permissions.includes('accounting.entry.read')) {
        return (
          <EntriesPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            currentUserId={me!.user_id}
          />
        );
      }
      if (route.tabId === 'az-tax' && permissions.includes('accounting.entry.read')) {
        return <AzTaxPage activeCompanyId={effectiveCompanyId} />;
      }
      if (route.tabId === 'setup' && permissions.includes('accounting.setup.read')) {
        return (
          <AccountingSetupPage permissions={permissions} activeCompanyId={effectiveCompanyId} />
        );
      }
      return <TrialBalancePage activeCompanyId={effectiveCompanyId} />;
    }
    if (route.moduleId === 'education' && educationTabs.length > 0) {
      if (route.tabId === 'courses' && permissions.includes('education.course.read')) {
        return (
          <CoursesPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            onInvoiceCreated={() => navigate('invoicing', 'invoices')}
          />
        );
      }
      if (route.tabId === 'universities' && permissions.includes('education.abroad.read')) {
        return <UniversitiesPage permissions={permissions} />;
      }
      if (route.tabId === 'applications' && permissions.includes('education.abroad.read')) {
        return (
          <ApplicationsPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            onInvoiceCreated={() => navigate('invoicing', 'invoices')}
          />
        );
      }
      return <StudentsPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
    }
    if (route.moduleId === 'settings') {
      if (route.tabId === 'team' && permissions.includes('core.user.read')) {
        return <TeamPage permissions={permissions} currentUserId={me!.user_id} />;
      }
      if (route.tabId === 'audit' && permissions.includes('core.audit.read')) {
        return <AuditLogPage />;
      }
      if (route.tabId === 'license') return <LicensePage />;
      return <SettingsPage me={me!} />;
    }
    if (route.tabId === 'parties' && permissions.includes('core.party.read')) {
      return <PartiesPage permissions={permissions} />;
    }
    if (route.tabId === 'companies' && permissions.includes('core.company.read')) {
      return <CompaniesPage permissions={permissions} />;
    }
    if (route.tabId === 'approvals' && permissions.includes('core.approval.read')) {
      return <ApprovalsPage permissions={permissions} currentUserId={me!.user_id} />;
    }
    if (route.tabId === 'imports') {
      return <DataImportPage permissions={permissions} />;
    }
    return <OverviewPage permissions={permissions} onNavigate={navigate} />;
  }

  return (
    <AppShell
      modules={modules}
      activeModuleId={route.moduleId}
      activeTabId={route.tabId}
      onNavigate={navigate}
      companies={companies}
      activeCompanyId={effectiveCompanyId}
      onSelectCompany={setActiveCompanyId}
      userDisplayName={me.display_name}
      userEmail={me.email}
      onLogout={() => void handleLogout()}
    >
      <Suspense
        fallback={<div className="py-16 text-center text-xs text-ink-muted">Loading…</div>}
      >
        {renderPage()}
      </Suspense>
    </AppShell>
  );
}
