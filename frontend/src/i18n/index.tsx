import { createContext, useContext, useState } from 'react';
import type { ReactNode } from 'react';

export type Locale = 'en' | 'az';

const az: Record<string, string> = {
  Workspace: 'İş sahəsi',
  Overview: 'İcmal',
  Parties: 'Tərəfdaşlar',
  'Companies & Branches': 'Şirkətlər və filiallar',
  Settings: 'Ayarlar',
  Account: 'Hesab',
  'Sign in to CoreBase': 'CoreBase-ə daxil olun',
  Email: 'E-poçt',
  Password: 'Şifrə',
  'Workspace slug (optional)': 'İş sahəsi kodu (istəyə bağlı)',
  'Sign in': 'Daxil ol',
  'Signing in…': 'Daxil olunur…',
  'Sign out': 'Çıxış',
  Companies: 'Şirkətlər',
  Customers: 'Müştərilər',
  Vendors: 'Təchizatçılar',
  'API Status': 'API statusu',
  Healthy: 'Aktiv',
  'New Party': 'Yeni tərəfdaş',
  'Edit Party': 'Tərəfdaşı redaktə et',
  'New Company': 'Yeni şirkət',
  'New Branch': 'Yeni filial',
  Search: 'Axtar',
  All: 'Hamısı',
  Name: 'Ad',
  Code: 'Kod',
  Type: 'Növ',
  Role: 'Rol',
  Status: 'Status',
  Active: 'Aktiv',
  Inactive: 'Deaktiv',
  Actions: 'Əməliyyatlar',
  Save: 'Yadda saxla',
  Cancel: 'Ləğv et',
  Create: 'Yarat',
  Edit: 'Redaktə',
  Organization: 'Təşkilat',
  Person: 'Şəxs',
  Currency: 'Valyuta',
  Country: 'Ölkə',
  'Tax ID': 'VÖEN',
  Phone: 'Telefon',
  Previous: 'Əvvəlki',
  Next: 'Növbəti',
  Language: 'Dil',
  Permissions: 'İcazələr',
  'No records found': 'Qeyd tapılmadı',
  'Team & Roles': 'Komanda və rollar',
  Approvals: 'Təsdiqlər',
  Users: 'İstifadəçilər',
  Roles: 'Rollar',
  'New User': 'Yeni istifadəçi',
  'New Role': 'Yeni rol',
  'Assign Role': 'Rol təyin et',
  Pending: 'Gözləmədə',
  Approved: 'Təsdiqləndi',
  Rejected: 'Rədd edildi',
  Approve: 'Təsdiqlə',
  Reject: 'Rədd et',
  Deactivate: 'Deaktiv et',
  Activate: 'Aktiv et',
  Deals: 'Sövdələşmələr',
  'New Deal': 'Yeni sövdələşmə',
  Sales: 'Satış',
  Quotations: 'Təkliflər',
  'New Quotation': 'Yeni təklif',
  Orders: 'Sifarişlər',
  'Price List': 'Qiymət cədvəli',
  Invoicing: 'Fakturalama',
  Invoices: 'Fakturalar',
  'New Invoice': 'Yeni faktura',
  Inventory: 'Anbar',
  Stock: 'Stok qalığı',
  Products: 'Məhsullar',
  Warehouses: 'Anbarlar',
  Movements: 'Hərəkətlər',
  Purchase: 'Alış',
  'Purchase Orders': 'Alış sifarişləri',
  'Vendor Bills': 'Təchizatçı fakturaları',
  Accounting: 'Mühasibatlıq',
  'Trial Balance': 'Sınaq balansı',
  'Journal Entries': 'Jurnal qeydləri',
  'Accounting Setup': 'Mühasibatlıq ayarları',
  'AZ Tax & VAT': 'Vergi və ƏDV',
  Activities: 'Fəaliyyətlər',
  'New Customer': 'Yeni müştəri',
  'New Vendor': 'Yeni təchizatçı',
  Payments: 'Ödənişlər',
  'Receivables & Aging': 'Debitor borcları',
  'System & License': 'Sistem və lisenziya',
};

interface I18nContextValue {
  locale: Locale;
  setLocale: (next: Locale) => void;
  t: (key: string) => string;
}

const I18nContext = createContext<I18nContextValue>({
  locale: 'en',
  setLocale: () => {},
  t: (k) => k,
});

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => {
    const saved = localStorage.getItem('corebase_locale');
    return saved === 'az' ? 'az' : 'en';
  });

  function setLocale(next: Locale) {
    localStorage.setItem('corebase_locale', next);
    setLocaleState(next);
  }

  function t(key: string): string {
    return locale === 'az' ? (az[key] ?? key) : key;
  }

  return <I18nContext.Provider value={{ locale, setLocale, t }}>{children}</I18nContext.Provider>;
}

export function useT() {
  return useContext(I18nContext);
}
