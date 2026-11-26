import {
  IconActivity,
  IconAdjustments,
  IconBook,
  IconBox,
  IconBriefcase,
  IconBuilding,
  IconBuildingWarehouse,
  IconCash,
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
  IconScale,
  IconSettings,
  IconShieldLock,
  IconShoppingCart,
  IconTag,
  IconTruck,
  IconUserCircle,
  IconUsers,
} from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api } from './api/client';
import { AccountingSetupPage } from './modules/accounting/AccountingSetupPage';
import { AzTaxPage } from './modules/accounting/AzTaxPage';
import { EntriesPage } from './modules/accounting/EntriesPage';
import { TrialBalancePage } from './modules/accounting/TrialBalancePage';
import { LoginPage } from './modules/auth/LoginPage';
import { ApprovalsPage } from './modules/core/ApprovalsPage';
import { CompaniesPage } from './modules/core/CompaniesPage';
import { LicensePage } from './modules/core/LicensePage';
import { OverviewPage } from './modules/core/OverviewPage';
import { PartiesPage } from './modules/core/PartiesPage';
import { SettingsPage } from './modules/core/SettingsPage';
import { TeamPage } from './modules/core/TeamPage';
import { ActivitiesPage } from './modules/crm/ActivitiesPage';
import { CustomersPage } from './modules/crm/CustomersPage';
import { DealsPage } from './modules/crm/DealsPage';
import { MovementsPage } from './modules/inventory/MovementsPage';
import { ProductsPage } from './modules/inventory/ProductsPage';
import { StockPage } from './modules/inventory/StockPage';
import { WarehousesPage } from './modules/inventory/WarehousesPage';
import { AgingPage } from './modules/invoicing/AgingPage';
import { InvoicesPage } from './modules/invoicing/InvoicesPage';
import { PaymentsPage } from './modules/invoicing/PaymentsPage';
import { PurchaseOrdersPage } from './modules/purchase/PurchaseOrdersPage';
import { VendorBillsPage } from './modules/purchase/VendorBillsPage';
import { VendorsPage } from './modules/purchase/VendorsPage';
import { OrdersPage } from './modules/sales/OrdersPage';
import { PriceListPage } from './modules/sales/PriceListPage';
import { QuotationsPage } from './modules/sales/QuotationsPage';
import { AppShell } from './theme/AppShell';
import type { NavModule } from './theme/AppShell';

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
          { id: 'entries', label: 'Journal Entries', icon: <IconListDetails size={17} /> },
          { id: 'az-tax', label: 'AZ Tax & VAT', icon: <IconReceiptTax size={17} /> },
        ]
      : []),
    ...(permissions.includes('accounting.setup.read')
      ? [{ id: 'setup', label: 'Accounting Setup', icon: <IconAdjustments size={17} /> }]
      : []),
  ];

  const settingsTabs = [
    { id: 'account', label: 'Account', icon: <IconUserCircle size={17} /> },
    ...(permissions.includes('core.user.read')
      ? [{ id: 'team', label: 'Team & Roles', icon: <IconShieldLock size={17} /> }]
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
    if (route.moduleId === 'settings') {
      if (route.tabId === 'team' && permissions.includes('core.user.read')) {
        return <TeamPage permissions={permissions} currentUserId={me!.user_id} />;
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
      {renderPage()}
    </AppShell>
  );
}
