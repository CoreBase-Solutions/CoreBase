import {
  IconActivity,
  IconAdjustments,
  IconBarcode,
  IconBook,
  IconBox,
  IconBriefcase,
  IconBuilding,
  IconBuildingBank,
  IconBuildingCommunity,
  IconBuildingFactory2,
  IconBuildingWarehouse,
  IconCalculator,
  IconCalendarTime,
  IconCash,
  IconCashBanknote,
  IconCashRegister,
  IconChalkboard,
  IconChecklist,
  IconClockDollar,
  IconFileDescription,
  IconFileInvoice,
  IconHistory,
  IconIdBadge2,
  IconKey,
  IconLayoutDashboard,
  IconListDetails,
  IconPackage,
  IconReceipt,
  IconReceiptTax,
  IconReportAnalytics,
  IconReportMoney,
  IconScale,
  IconSchool,
  IconSettings,
  IconShieldCheck,
  IconShieldLock,
  IconShoppingCart,
  IconSparkles,
  IconTag,
  IconTools,
  IconTruck,
  IconUpload,
  IconUserCircle,
  IconUsers,
  IconUsersGroup,
  IconWorld,
} from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Suspense, lazy, useEffect, useMemo, useState } from 'react';
import { api } from './api/client';
import { useCompanies } from './api/queries';
import { CommandPalette } from './components/CommandPalette';
import { ErrorBoundary } from './components/ErrorBoundary';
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
const TreasuryPage = lazy(() =>
  import('./modules/accounting/TreasuryPage').then((m) => ({ default: m.TreasuryPage })),
);
const TaxReportsPage = lazy(() =>
  import('./modules/accounting/TaxReportsPage').then((m) => ({ default: m.TaxReportsPage })),
);
const AccountingSetupPage = lazy(() =>
  import('./modules/accounting/AccountingSetupPage').then((m) => ({
    default: m.AccountingSetupPage,
  })),
);
const ComplianceCopilotPage = lazy(() =>
  import('./modules/compliance/ComplianceCopilotPage').then((m) => ({
    default: m.ComplianceCopilotPage,
  })),
);

const HrPayrollPage = lazy(() =>
  import('./modules/hr/HrPayrollPage').then((m) => ({
    default: m.HrPayrollPage,
  })),
);

const FixedAssetsPage = lazy(() =>
  import('./modules/operations/FixedAssetsPage').then((m) => ({
    default: m.FixedAssetsPage,
  })),
);
const PosEkassaPage = lazy(() =>
  import('./modules/operations/PosEkassaPage').then((m) => ({
    default: m.PosEkassaPage,
  })),
);
const WmsLandedCostPage = lazy(() =>
  import('./modules/operations/WmsLandedCostPage').then((m) => ({
    default: m.WmsLandedCostPage,
  })),
);
const MrpPage = lazy(() =>
  import('./modules/operations/MrpPage').then((m) => ({
    default: m.MrpPage,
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
  if (parts[0] === 'treasury') {
    return { moduleId: 'accounting', tabId: 'treasury' };
  }
  if (parts[0] === 'tax-reports') {
    return { moduleId: 'accounting', tabId: 'tax-reports' };
  }
  if (parts[0] === 'assets') {
    return { moduleId: 'accounting', tabId: 'assets' };
  }
  if (parts[0] === 'compliance' || parts[0] === 'copilot') {
    return { moduleId: 'accounting', tabId: 'compliance' };
  }
  if (parts[0] === 'pos') {
    return { moduleId: 'pos', tabId: parts[1] || 'register' };
  }
  if (parts[0] === 'wms') {
    return { moduleId: 'inventory', tabId: 'wms' };
  }
  if (parts[0] === 'mrp') {
    return { moduleId: 'inventory', tabId: 'mrp' };
  }
  if (parts[0] === 'hr') {
    return { moduleId: 'hr', tabId: parts[1] || 'employees' };
  }
  return {
    moduleId: parts[0] || 'workspace',
    tabId: parts[1] || 'overview',
  };
}

const ACTIVE_COMPANY_STORAGE_KEY = 'corebase.activeCompanyId';

function readStoredCompanyId(): string | null {
  try {
    return localStorage.getItem(ACTIVE_COMPANY_STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeStoredCompanyId(companyId: string | null) {
  try {
    if (companyId) {
      localStorage.setItem(ACTIVE_COMPANY_STORAGE_KEY, companyId);
    } else {
      localStorage.removeItem(ACTIVE_COMPANY_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors (e.g. private browsing restrictions)
  }
}

export function App() {
  const qc = useQueryClient();
  const [route, setRoute] = useState(parsePath);
  const [activeCompanyId, setActiveCompanyId] = useState<string | null>(readStoredCompanyId);
  const [paletteOpen, setPaletteOpen] = useState(false);

  function handleSelectCompany(companyId: string) {
    setActiveCompanyId(companyId);
    writeStoredCompanyId(companyId);
  }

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
  const permissions = useMemo(() => me?.permissions ?? [], [me?.permissions]);

  const companiesQ = useCompanies(Boolean(me && permissions.includes('core.company.read')));

  const modules: NavModule[] = useMemo(() => {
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
      ...(permissions.includes('core.party.write') ||
      permissions.includes('inventory.product.write') ||
      permissions.includes('inventory.stock.write')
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
            { id: 'wms', label: 'WMS & Customs YGB', icon: <IconBarcode size={17} /> },
            { id: 'mrp', label: 'Production (MRP)', icon: <IconTools size={17} /> },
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
            { id: 'treasury', label: 'Treasury & Cash', icon: <IconBuildingBank size={17} /> },
            { id: 'assets', label: 'Fixed Assets', icon: <IconBuildingFactory2 size={17} /> },
            { id: 'tax-reports', label: 'AZ 2026 Tax & Reports', icon: <IconReportMoney size={17} /> },
            { id: 'az-tax', label: 'AZ Tax & VAT', icon: <IconReceiptTax size={17} /> },
            {
              id: 'compliance',
              label: 'CFO Copilot & Compliance',
              icon: <IconSparkles size={17} />,
            },
          ]
        : []),
      ...(permissions.includes('accounting.setup.read')
        ? [{ id: 'setup', label: 'Accounting Setup', icon: <IconAdjustments size={17} /> }]
        : []),
    ];

    const posTabs = permissions.includes('accounting.entry.read')
      ? [{ id: 'register', label: 'POS & NKA E-Kassa', icon: <IconCashRegister size={17} /> }]
      : [];

    const hrTabs = permissions.includes('accounting.entry.read')
      ? [
          {
            id: 'employees',
            label: 'Employees & Org Structure',
            icon: <IconUsersGroup size={17} />,
          },
          { id: 'timesheets', label: 'Timesheets', icon: <IconCalendarTime size={17} /> },
          { id: 'payroll', label: 'Payroll Runs', icon: <IconCashBanknote size={17} /> },
          {
            id: 'calculator',
            label: '2026–2028 Payroll Calculator',
            icon: <IconCalculator size={17} />,
          },
        ]
      : [];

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
      ...(permissions.includes('core.module.manage')
        ? [{ id: 'license', label: 'System & License', icon: <IconKey size={17} /> }]
        : []),
    ];

    return [
      {
        id: 'workspace',
        label: 'Workspace',
        group: 'core',
        icon: <IconLayoutDashboard size={20} />,
        tabs: workspaceTabs,
      },
      ...(crmTabs.length > 0
        ? [
            {
              id: 'crm',
              label: 'CRM',
              group: 'commercial' as const,
              icon: <IconBriefcase size={20} />,
              tabs: crmTabs,
            },
          ]
        : []),
      ...(salesTabs.length > 0
        ? [
            {
              id: 'sales',
              label: 'Sales',
              group: 'commercial' as const,
              icon: <IconShoppingCart size={20} />,
              tabs: salesTabs,
            },
          ]
        : []),
      ...(invoicingTabs.length > 0
        ? [
            {
              id: 'invoicing',
              label: 'Invoicing',
              group: 'commercial' as const,
              icon: <IconFileInvoice size={20} />,
              tabs: invoicingTabs,
            },
          ]
        : []),
      ...(posTabs.length > 0
        ? [
            {
              id: 'pos',
              label: 'POS / E-Kassa',
              group: 'commercial' as const,
              icon: <IconCashRegister size={20} />,
              tabs: posTabs,
            },
          ]
        : []),
      ...(inventoryTabs.length > 0
        ? [
            {
              id: 'inventory',
              label: 'Inventory',
              group: 'operations' as const,
              icon: <IconPackage size={20} />,
              tabs: inventoryTabs,
            },
          ]
        : []),
      ...(purchaseTabs.length > 0
        ? [
            {
              id: 'purchase',
              label: 'Purchase',
              group: 'operations' as const,
              icon: <IconTruck size={20} />,
              tabs: purchaseTabs,
            },
          ]
        : []),
      ...(hrTabs.length > 0
        ? [
            {
              id: 'hr',
              label: 'HR & Payroll',
              group: 'operations' as const,
              icon: <IconIdBadge2 size={20} />,
              tabs: hrTabs,
            },
          ]
        : []),
      ...(accountingTabs.length > 0
        ? [
            {
              id: 'accounting',
              label: 'Accounting',
              group: 'finance' as const,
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
              group: 'finance' as const,
              icon: <IconSchool size={20} />,
              tabs: educationTabs,
            },
          ]
        : []),
      ...(settingsTabs.length > 0
        ? [
            {
              id: 'settings',
              label: 'Settings',
              group: 'finance' as const,
              icon: <IconSettings size={20} />,
              tabs: settingsTabs,
            },
          ]
        : []),
    ];
  }, [permissions]);

  const activeModule = modules.find((m) => m.id === route.moduleId) ?? modules[0];
  const activeTab = activeModule.tabs.find((tab) => tab.id === route.tabId) ?? activeModule.tabs[0];

  useEffect(() => {
    if (!me) return;
    const canonicalPath = `/${activeModule.id}/${activeTab.id}`;
    if (location.pathname !== canonicalPath) {
      window.history.replaceState(null, '', canonicalPath);
    }
  }, [me, activeModule.id, activeTab.id]);

  async function handleLogout() {
    try {
      await api.POST('/api/v1/auth/logout');
    } finally {
      setActiveCompanyId(null);
      writeStoredCompanyId(null);
      setPaletteOpen(false);
      qc.clear();
      qc.setQueryData(['auth', 'me'], null);
    }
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
  const effectiveCompanyId = companies.some((c) => c.id === activeCompanyId)
    ? activeCompanyId
    : (companies[0]?.id ?? null);

  function renderPage() {
    const key = `${activeModule.id}/${activeTab.id}`;
    switch (key) {
      // CRM
      case 'crm/deals':
        return <DealsPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'crm/customers':
        return <CustomersPage permissions={permissions} />;
      case 'crm/activities':
        return <ActivitiesPage permissions={permissions} />;

      // Sales
      case 'sales/quotations':
        return (
          <QuotationsPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            onOrderCreated={() => navigate('sales', 'orders')}
          />
        );
      case 'sales/orders':
        return (
          <OrdersPage
            permissions={permissions}
            onInvoiceCreated={() => navigate('invoicing', 'invoices')}
          />
        );
      case 'sales/prices':
        return <PriceListPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;

      // Invoicing
      case 'invoicing/invoices':
        return <InvoicesPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'invoicing/payments':
        return <PaymentsPage permissions={permissions} />;
      case 'invoicing/aging':
        return <AgingPage permissions={permissions} />;

      // Inventory
      case 'inventory/stock':
        return <StockPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'inventory/products':
        return <ProductsPage permissions={permissions} />;
      case 'inventory/warehouses':
        return <WarehousesPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'inventory/movements':
        return <MovementsPage permissions={permissions} />;
      case 'inventory/wms':
        return <WmsLandedCostPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'inventory/mrp':
        return <MrpPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;

      // Purchase
      case 'purchase/orders':
        return (
          <PurchaseOrdersPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            onBillCreated={() => navigate('purchase', 'bills')}
          />
        );
      case 'purchase/bills':
        return <VendorBillsPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'purchase/vendors':
        return <VendorsPage permissions={permissions} />;

      // Accounting
      case 'accounting/trial-balance':
        return <TrialBalancePage activeCompanyId={effectiveCompanyId} />;
      case 'accounting/statements':
        return <FinancialStatementsPage activeCompanyId={effectiveCompanyId} />;
      case 'accounting/entries':
        return (
          <EntriesPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            currentUserId={me!.user_id}
          />
        );
      case 'accounting/treasury':
        return <TreasuryPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'accounting/assets':
        return <FixedAssetsPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'accounting/tax-reports':
        return <TaxReportsPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'accounting/az-tax':
        return <AzTaxPage activeCompanyId={effectiveCompanyId} />;
      case 'accounting/compliance':
        return (
          <ComplianceCopilotPage permissions={permissions} activeCompanyId={effectiveCompanyId} />
        );
      case 'accounting/setup':
        return (
          <AccountingSetupPage permissions={permissions} activeCompanyId={effectiveCompanyId} />
        );

      // POS / E-Kassa
      case 'pos/register':
        return <PosEkassaPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;

      // HR & Payroll
      case 'hr/employees':
      case 'hr/timesheets':
      case 'hr/payroll':
      case 'hr/calculator':
        return (
          <HrPayrollPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            activeTab={activeTab.id as 'employees' | 'timesheets' | 'payroll' | 'calculator'}
            onTabChange={(tab) => navigate('hr', tab)}
          />
        );

      // Education
      case 'education/students':
        return <StudentsPage permissions={permissions} activeCompanyId={effectiveCompanyId} />;
      case 'education/courses':
        return (
          <CoursesPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            onInvoiceCreated={() => navigate('invoicing', 'invoices')}
          />
        );
      case 'education/universities':
        return <UniversitiesPage permissions={permissions} />;
      case 'education/applications':
        return (
          <ApplicationsPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            onInvoiceCreated={() => navigate('invoicing', 'invoices')}
          />
        );

      // Settings
      case 'settings/account':
        return (
          <SettingsPage
            me={me!}
            onSignedOutAll={() => {
              setActiveCompanyId(null);
              writeStoredCompanyId(null);
              setPaletteOpen(false);
              qc.clear();
              qc.setQueryData(['auth', 'me'], null);
            }}
          />
        );
      case 'settings/team':
        return <TeamPage permissions={permissions} currentUserId={me!.user_id} />;
      case 'settings/audit':
        return <AuditLogPage />;
      case 'settings/license':
        return <LicensePage />;

      // Workspace
      case 'workspace/parties':
        return <PartiesPage permissions={permissions} />;
      case 'workspace/companies':
        return <CompaniesPage permissions={permissions} />;
      case 'workspace/approvals':
        return <ApprovalsPage permissions={permissions} currentUserId={me!.user_id} />;
      case 'workspace/imports':
        return <DataImportPage permissions={permissions} />;
      case 'workspace/overview':
      default:
        return (
          <OverviewPage
            permissions={permissions}
            activeCompanyId={effectiveCompanyId}
            onNavigate={navigate}
          />
        );
    }
  }

  return (
    <>
      <AppShell
        modules={modules}
        activeModuleId={activeModule.id}
        activeTabId={activeTab.id}
        onNavigate={navigate}
        companies={companies}
        activeCompanyId={effectiveCompanyId}
        onSelectCompany={handleSelectCompany}
        userDisplayName={me.display_name}
        userEmail={me.email}
        onLogout={() => void handleLogout()}
        onOpenCommandPalette={() => setPaletteOpen(true)}
      >
        <ErrorBoundary key={`${activeModule.id}/${activeTab.id}`}>
          <Suspense
            fallback={<div className="py-16 text-center text-xs text-ink-muted">Loading…</div>}
          >
            {renderPage()}
          </Suspense>
        </ErrorBoundary>
      </AppShell>
      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        modules={modules}
        onNavigate={navigate}
      />
    </>
  );
}
