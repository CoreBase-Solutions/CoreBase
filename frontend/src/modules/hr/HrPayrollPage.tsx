import {
  IconBriefcase,
  IconBuilding,
  IconCalculator,
  IconCalendarTime,
  IconCashBanknote,
  IconCheck,
  IconChevronDown,
  IconChevronUp,
  IconCode,
  IconCopy,
  IconDownload,
  IconEdit,
  IconFileSpreadsheet,
  IconFileTypeCsv,
  IconFileTypePdf,
  IconPlus,
  IconRefresh,
  IconUserPlus,
  IconUsersGroup,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { ConfirmDialog, useConfirm } from '../../components/ConfirmDialog';
import {
  formatDecimal,
  formatMoney,
  parseDecimalScaled,
  subDecimals,
  sumDecimals,
} from '../../components/money';
import { useToast } from '../../components/ToastProvider';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  Pagination,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

export type HrTab = 'employees' | 'timesheets' | 'payroll' | 'calculator';

type EmployeeOut = components['schemas']['EmployeeOut'];
type EmployeeSector = components['schemas']['EmployeeCreate']['sector'];
type ContractType = components['schemas']['EmployeeCreate']['contract_type'];
type WorkPlaceType = components['schemas']['EmployeeCreate']['work_place_type'];
type EmployeeStatus = NonNullable<components['schemas']['EmployeeUpdate']['status']>;
type TimesheetOut = components['schemas']['TimesheetOut'];
type PayrollRunOut = components['schemas']['PayrollRunOut'];
type PayrollPreviewOut = components['schemas']['PayrollPreviewOut'];

const PAGE_SIZE = 20;

const MONTHS: Array<{ value: number; label: string }> = [
  { value: 1, label: 'January' },
  { value: 2, label: 'February' },
  { value: 3, label: 'March' },
  { value: 4, label: 'April' },
  { value: 5, label: 'May' },
  { value: 6, label: 'June' },
  { value: 7, label: 'July' },
  { value: 8, label: 'August' },
  { value: 9, label: 'September' },
  { value: 10, label: 'October' },
  { value: 11, label: 'November' },
  { value: 12, label: 'December' },
];

function defaultHrYear(): number {
  return Math.max(2026, new Date().getFullYear());
}

function defaultHrMonth(): number {
  return new Date().getMonth() + 1;
}

function endOfMonthIso(year: number, month: number): string {
  const lastDay = new Date(year, month, 0).getDate();
  return `${year}-${String(month).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`;
}

function formatPct(numerator: string, denominator: string): string {
  const den = parseDecimalScaled(denominator);
  if (den <= 0n) return '0.00';
  const num = parseDecimalScaled(numerator);
  const scaled = (num * 10000n + den / 2n) / den;
  const intPart = scaled / 100n;
  const fracPart = (scaled % 100n).toString().padStart(2, '0');
  return `${intPart.toString()}.${fracPart}`;
}

function sectorLabel(sector: string, t: (key: string) => string): string {
  return sector === 'state_oil' ? t('State / Oil-Gas') : t('Private Non-Oil');
}

function employeeStatusTone(status: string): 'success' | 'warning' | 'danger' | 'neutral' {
  if (status === 'active') return 'success';
  if (status === 'on_leave') return 'warning';
  if (status === 'terminated') return 'danger';
  return 'neutral';
}

function employeeStatusLabel(status: string, t: (key: string) => string): string {
  if (status === 'active') return t('Active');
  if (status === 'on_leave') return t('On Leave');
  if (status === 'terminated') return t('Terminated');
  return status;
}

function runStatusTone(status: string): 'success' | 'primary' | 'warning' | 'neutral' {
  if (status === 'approved') return 'success';
  if (status === 'paid') return 'primary';
  if (status === 'draft') return 'warning';
  return 'neutral';
}

function runStatusLabel(status: string, t: (key: string) => string): string {
  if (status === 'approved') return t('Approved');
  if (status === 'paid') return t('Paid');
  if (status === 'draft') return t('Draft');
  return status;
}

export function HrPayrollPage({
  permissions,
  activeCompanyId,
  activeTab: controlledTab,
  onTabChange,
}: {
  permissions: string[];
  activeCompanyId: string | null;
  activeTab?: HrTab;
  onTabChange?: (tab: HrTab) => void;
}) {
  const { t } = useT();
  const [internalTab, setInternalTab] = useState<HrTab>('employees');

  const activeTab = controlledTab ?? internalTab;
  const setActiveTab = (next: HrTab) => {
    if (onTabChange) {
      onTabChange(next);
    } else {
      setInternalTab(next);
    }
  };

  const canSetup = permissions.includes('accounting.setup.write');
  const canDraft = permissions.includes('accounting.entry.draft');
  const canPost = permissions.includes('accounting.entry.post');

  return (
    <div className="space-y-5">
      <PageHeader pretitle={t('HR & Payroll')} title={t('HR & Payroll')} />

      {!controlledTab && (
        <div className="inline-flex flex-wrap rounded-lg border border-border bg-surface p-1 gap-1">
          {(
            [
              {
                id: 'employees',
                label: t('Employees & Org Structure'),
                icon: <IconUsersGroup size={15} />,
              },
              { id: 'timesheets', label: t('Timesheets'), icon: <IconCalendarTime size={15} /> },
              { id: 'payroll', label: t('Payroll Runs'), icon: <IconCashBanknote size={15} /> },
              {
                id: 'calculator',
                label: t('2026–2028 Payroll Calculator'),
                icon: <IconCalculator size={15} />,
              },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 h-8 rounded text-xs font-medium transition-colors cursor-pointer ${
                activeTab === tab.id
                  ? 'bg-primary text-white shadow-2xs'
                  : 'text-ink-muted hover:text-ink hover:bg-surface-subtle'
              }`}
            >
              {tab.icon}
              {tab.label}
            </button>
          ))}
        </div>
      )}

      {activeTab === 'calculator' ? (
        <PayrollCalculatorTab />
      ) : !activeCompanyId ? (
        <Card>
          <EmptyState
            title={t('No company selected')}
            description={t('Select a legal company from the top bar to manage HR and payroll.')}
          />
        </Card>
      ) : activeTab === 'employees' ? (
        <EmployeesOrgTab
          activeCompanyId={activeCompanyId}
          canSetup={canSetup}
          canDraft={canDraft}
        />
      ) : activeTab === 'timesheets' ? (
        <TimesheetsTab activeCompanyId={activeCompanyId} canDraft={canDraft} />
      ) : (
        <PayrollRunsTab
          activeCompanyId={activeCompanyId}
          canDraft={canDraft}
          canPost={canPost}
        />
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 1: Employees & Org Structure                                           */
/* -------------------------------------------------------------------------- */

function EmployeesOrgTab({
  activeCompanyId,
  canSetup,
  canDraft,
}: {
  activeCompanyId: string;
  canSetup: boolean;
  canDraft: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<'all' | EmployeeStatus>('all');
  const [offset, setOffset] = useState(0);

  // Modals
  const [deptModalOpen, setDeptModalOpen] = useState(false);
  const [posModalOpen, setPosModalOpen] = useState(false);
  const [empModalOpen, setEmpModalOpen] = useState(false);
  const [editingEmp, setEditingEmp] = useState<EmployeeOut | null>(null);
  const [emasEmp, setEmasEmp] = useState<EmployeeOut | null>(null);
  const [orderEmp, setOrderEmp] = useState<EmployeeOut | null>(null);
  const [formError, setFormError] = useState('');

  // Department form
  const [deptCode, setDeptCode] = useState('');
  const [deptName, setDeptName] = useState('');

  // Position form
  const [posCode, setPosCode] = useState('');
  const [posTitle, setPosTitle] = useState('');
  const [posDeptId, setPosDeptId] = useState('');
  const [posFte, setPosFte] = useState('1.00');
  const [posBaseSalary, setPosBaseSalary] = useState('1500');
  const [posCurrency, setPosCurrency] = useState('AZN');

  // Employee create/edit form
  const [empCode, setEmpCode] = useState('');
  const [empFullName, setEmpFullName] = useState('');
  const [empDeptId, setEmpDeptId] = useState('');
  const [empPosId, setEmpPosId] = useState('');
  const [empFin, setEmpFin] = useState('');
  const [empIdCard, setEmpIdCard] = useState('');
  const [empSsn, setEmpSsn] = useState('');
  const [empIban, setEmpIban] = useState('');
  const [empEmail, setEmpEmail] = useState('');
  const [empPhone, setEmpPhone] = useState('');
  const [empAddress, setEmpAddress] = useState('');
  const [empSector, setEmpSector] = useState<EmployeeSector>('private_non_oil');
  const [empTaxExemption, setEmpTaxExemption] = useState('0');
  const [empFte, setEmpFte] = useState('1.00');
  const [empGrossSalary, setEmpGrossSalary] = useState('1500');
  const [empCurrency, setEmpCurrency] = useState('AZN');
  const [empContractType, setEmpContractType] = useState<ContractType>('indefinite');
  const [empWorkPlaceType, setEmpWorkPlaceType] = useState<WorkPlaceType>('primary');
  const [empHireDate, setEmpHireDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [empStatus, setEmpStatus] = useState<EmployeeStatus>('active');
  const [empTermDate, setEmpTermDate] = useState('');

  const departmentsQ = useQuery({
    queryKey: ['hr', 'departments', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/hr/departments', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const positionsQ = useQuery({
    queryKey: ['hr', 'positions', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/hr/positions', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const employeesQ = useQuery({
    queryKey: ['hr', 'employees', activeCompanyId, statusFilter, offset],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/hr/employees', {
        params: {
          query: {
            company_id: activeCompanyId,
            status: statusFilter === 'all' ? undefined : statusFilter,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (error) throw error;
      return data;
    },
  });

  const emasQ = useQuery({
    queryKey: ['hr', 'emas-payload', emasEmp?.id],
    enabled: Boolean(emasEmp),
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/hr/employees/{employee_id}/emas-payload', {
        params: { path: { employee_id: emasEmp!.id } },
      });
      if (error) throw error;
      return data;
    },
  });

  const createDepartment = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/hr/departments', {
        body: {
          company_id: activeCompanyId,
          code: deptCode.trim().toUpperCase(),
          name: deptName.trim(),
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['hr', 'departments'] });
      setDeptModalOpen(false);
      toast.success(t('Department created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const createPosition = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/hr/positions', {
        body: {
          company_id: activeCompanyId,
          department_id: posDeptId || null,
          code: posCode.trim().toUpperCase(),
          title: posTitle.trim(),
          fte_units: posFte.trim() || '1.00',
          base_salary: posBaseSalary.trim() || '0',
          currency: posCurrency.trim().toUpperCase() || 'AZN',
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['hr', 'positions'] });
      setPosModalOpen(false);
      toast.success(t('Position created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const createEmployee = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/hr/employees', {
        body: {
          company_id: activeCompanyId,
          department_id: empDeptId || null,
          position_id: empPosId || null,
          employee_code: empCode.trim().toUpperCase(),
          full_name: empFullName.trim(),
          fin_code: empFin.trim().toUpperCase() || null,
          id_card_number: empIdCard.trim() || null,
          ssn_number: empSsn.trim() || null,
          bank_iban: empIban.trim().toUpperCase() || null,
          email: empEmail.trim() || null,
          phone: empPhone.trim() || null,
          address: empAddress.trim() || null,
          sector: empSector,
          tax_exemption_azn: empTaxExemption.trim() || '0',
          fte: empFte.trim() || '1.00',
          gross_salary: empGrossSalary.trim() || '0',
          currency: empCurrency.trim().toUpperCase() || 'AZN',
          contract_type: empContractType,
          work_place_type: empWorkPlaceType,
          hire_date: empHireDate,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['hr', 'employees'] });
      setEmpModalOpen(false);
      toast.success(t('Employee created.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const updateEmployee = useMutation({
    mutationFn: async () => {
      if (!editingEmp) throw new Error('No employee selected.');
      const { data, error } = await api.PATCH('/api/v1/hr/employees/{employee_id}', {
        params: { path: { employee_id: editingEmp.id } },
        body: {
          version: editingEmp.version,
          department_id: empDeptId || null,
          position_id: empPosId || null,
          full_name: empFullName.trim(),
          fin_code: empFin.trim().toUpperCase() || null,
          bank_iban: empIban.trim().toUpperCase() || null,
          sector: empSector,
          tax_exemption_azn: empTaxExemption.trim() || '0',
          fte: empFte.trim() || '1.00',
          gross_salary: empGrossSalary.trim() || '0',
          status: empStatus,
          termination_date: empTermDate.trim() || null,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['hr', 'employees'] });
      setEmpModalOpen(false);
      setEditingEmp(null);
      toast.success(t('Employee updated.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const departments = departmentsQ.data ?? [];
  const positions = positionsQ.data ?? [];
  const employees = employeesQ.data?.items ?? [];
  const totalEmployees = employeesQ.data?.total ?? 0;

  const deptById = new Map(departments.map((d) => [d.id, d]));
  const posById = new Map(positions.map((p) => [p.id, p]));

  function openCreateEmployee() {
    setFormError('');
    setEditingEmp(null);
    setEmpCode('');
    setEmpFullName('');
    setEmpDeptId('');
    setEmpPosId('');
    setEmpFin('');
    setEmpIdCard('');
    setEmpSsn('');
    setEmpIban('');
    setEmpEmail('');
    setEmpPhone('');
    setEmpAddress('');
    setEmpSector('private_non_oil');
    setEmpTaxExemption('0');
    setEmpFte('1.00');
    setEmpGrossSalary('1500');
    setEmpCurrency('AZN');
    setEmpContractType('indefinite');
    setEmpWorkPlaceType('primary');
    setEmpHireDate(new Date().toISOString().slice(0, 10));
    setEmpStatus('active');
    setEmpTermDate('');
    setEmpModalOpen(true);
  }

  function openEditEmployee(emp: EmployeeOut) {
    setFormError('');
    setEditingEmp(emp);
    setEmpCode(emp.employee_code);
    setEmpFullName(emp.full_name);
    setEmpDeptId(emp.department_id ?? '');
    setEmpPosId(emp.position_id ?? '');
    setEmpFin(emp.fin_code ?? '');
    setEmpIdCard(emp.id_card_number ?? '');
    setEmpSsn(emp.ssn_number ?? '');
    setEmpIban(emp.bank_iban ?? '');
    setEmpEmail(emp.email ?? '');
    setEmpPhone(emp.phone ?? '');
    setEmpAddress(emp.address ?? '');
    setEmpSector(emp.sector === 'state_oil' ? 'state_oil' : 'private_non_oil');
    setEmpTaxExemption(emp.tax_exemption_azn);
    setEmpFte(emp.fte);
    setEmpGrossSalary(emp.gross_salary);
    setEmpCurrency(emp.currency);
    setEmpContractType(emp.contract_type === 'fixed_term' ? 'fixed_term' : 'indefinite');
    setEmpWorkPlaceType(emp.work_place_type === 'secondary' ? 'secondary' : 'primary');
    setEmpHireDate(emp.hire_date);
    setEmpStatus(
      emp.status === 'on_leave' || emp.status === 'terminated' ? emp.status : 'active',
    );
    setEmpTermDate(emp.termination_date ?? '');
    setEmpModalOpen(true);
  }

  const emasJsonString = emasQ.data ? JSON.stringify(emasQ.data, null, 2) : '';

  async function copyEmasJson() {
    if (!emasJsonString) return;
    try {
      await navigator.clipboard.writeText(emasJsonString);
      toast.success(t('Copied to clipboard.'));
    } catch {
      toast.error(t('Could not copy to clipboard.'));
    }
  }

  function downloadEmasJson() {
    if (!emasJsonString || !emasEmp) return;
    const blob = new Blob([emasJsonString], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `emas-${emasEmp.employee_code}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-5">
      {/* Org Structure: Departments + Positions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Departments */}
        <Card>
          <CardHeader
            title={t('Departments')}
            subtitle={t(
              'Organizational departments for employee assignment and payroll cost grouping.',
            )}
            action={
              canSetup && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setFormError('');
                    setDeptCode('');
                    setDeptName('');
                    setDeptModalOpen(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('New Department')}
                </Button>
              )
            }
          />
          {departmentsQ.isError && (
            <QueryError
              error={departmentsQ.error}
              onRetry={() => void departmentsQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}
          {departments.length === 0 && !departmentsQ.isLoading && !departmentsQ.isError ? (
            <EmptyState
              title={t('No departments yet')}
              description={t(
                'Create your first department (e.g. ENG, FIN, HR) to structure your organization.',
              )}
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    <th className="px-5 py-2.5">{t('Code')}</th>
                    <th className="px-4 py-2.5">{t('Name')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Status')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-sm">
                  {departments.map((dept) => (
                    <tr key={dept.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-2.5 font-mono text-xs font-semibold text-primary">
                        {dept.code}
                      </td>
                      <td className="px-4 py-2.5 text-ink flex items-center gap-2">
                        <IconBuilding size={15} className="text-ink-muted shrink-0" />
                        <span>{dept.name}</span>
                      </td>
                      <td className="px-4 py-2.5 text-right">
                        <Badge tone={dept.is_active ? 'success' : 'neutral'}>
                          {dept.is_active ? t('Active') : t('Inactive')}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {/* Positions / Staffing Table */}
        <Card>
          <CardHeader
            title={t('Positions (Staffing Table)')}
            subtitle={t('Approved staffing positions with FTE units and base monthly salary.')}
            action={
              canSetup && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setFormError('');
                    setPosCode('');
                    setPosTitle('');
                    setPosDeptId(departments[0]?.id ?? '');
                    setPosFte('1.00');
                    setPosBaseSalary('1500');
                    setPosCurrency('AZN');
                    setPosModalOpen(true);
                  }}
                >
                  <IconPlus size={14} />
                  {t('New Position')}
                </Button>
              )
            }
          />
          {positionsQ.isError && (
            <QueryError
              error={positionsQ.error}
              onRetry={() => void positionsQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}
          {positions.length === 0 && !positionsQ.isLoading && !positionsQ.isError ? (
            <EmptyState
              title={t('No positions yet')}
              description={t('Define staffing positions with FTE units and base salaries.')}
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    <th className="px-5 py-2.5">{t('Code')}</th>
                    <th className="px-4 py-2.5">{t('Title')}</th>
                    <th className="px-4 py-2.5">{t('Department')}</th>
                    <th className="px-4 py-2.5 text-right">{t('FTE Units')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Base Salary')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-sm">
                  {positions.map((pos) => (
                    <tr key={pos.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-2.5 font-mono text-xs font-semibold text-primary">
                        {pos.code}
                      </td>
                      <td className="px-4 py-2.5 text-ink">
                        <div className="flex items-center gap-1.5">
                          <IconBriefcase size={14} className="text-ink-muted shrink-0" />
                          <span>{pos.title}</span>
                        </div>
                      </td>
                      <td className="px-4 py-2.5 text-xs text-ink-muted">
                        {pos.department_id && deptById.has(pos.department_id)
                          ? deptById.get(pos.department_id)!.name
                          : '—'}
                      </td>
                      <td className="px-4 py-2.5 text-right tabular-nums text-xs text-ink">
                        {formatDecimal(pos.fte_units)}
                      </td>
                      <td className="px-4 py-2.5 text-right tabular-nums font-medium text-ink">
                        {formatMoney(pos.base_salary, pos.currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      {/* Employees Directory */}
      <Card>
        <CardHeader
          title={t('Employees')}
          subtitle={t(
            'Employee directory, AZ tax sector, FIN/SSN, IBAN, ƏMAS payload & official HR orders.',
          )}
          action={
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-md border border-border overflow-hidden text-xs">
                {(
                  [
                    { id: 'all', label: t('All') },
                    { id: 'active', label: t('Active') },
                    { id: 'on_leave', label: t('On Leave') },
                    { id: 'terminated', label: t('Terminated') },
                  ] as const
                ).map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => {
                      setStatusFilter(f.id);
                      setOffset(0);
                    }}
                    className={`px-2.5 h-8 font-medium cursor-pointer ${
                      statusFilter === f.id
                        ? 'bg-primary-soft text-primary'
                        : 'bg-surface text-ink-muted hover:text-ink'
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              {canDraft && (
                <Button size="sm" variant="primary" onClick={openCreateEmployee}>
                  <IconUserPlus size={14} />
                  {t('New Employee')}
                </Button>
              )}
            </div>
          }
        />

        {employeesQ.isError && (
          <QueryError
            error={employeesQ.error}
            onRetry={() => void employeesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {employees.length === 0 && !employeesQ.isLoading && !employeesQ.isError ? (
          <EmptyState
            title={t('No employees yet')}
            description={t(
              'Add employees with FIN, SSN, IBAN, and AZ tax sector to run monthly payroll.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Employee')}</th>
                  <th className="px-4 py-2.5">{t('Department')} / {t('Position')}</th>
                  <th className="px-4 py-2.5">{t('FIN Code')} / IBAN</th>
                  <th className="px-4 py-2.5">{t('Sector')}</th>
                  <th className="px-4 py-2.5 text-right">{t('FTE')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Gross Salary')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {employees.map((emp) => {
                  const dept = emp.department_id ? deptById.get(emp.department_id) : undefined;
                  const pos = emp.position_id ? posById.get(emp.position_id) : undefined;
                  return (
                    <tr key={emp.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-medium text-ink">{emp.full_name}</div>
                        <div className="text-xs text-ink-muted font-mono">
                          {emp.employee_code} · {emp.hire_date}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <div className="text-ink">{pos ? pos.title : '—'}</div>
                        <div className="text-ink-muted">{dept ? dept.name : '—'}</div>
                      </td>
                      <td className="px-4 py-3 text-xs font-mono">
                        <div className="text-ink">
                          {emp.fin_code ? `FIN: ${emp.fin_code}` : '—'}
                        </div>
                        <div className="text-ink-muted truncate max-w-[180px]" title={emp.bank_iban ?? ''}>
                          {emp.bank_iban || (emp.ssn_number ? `SSN: ${emp.ssn_number}` : '—')}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={emp.sector === 'state_oil' ? 'warning' : 'primary'}>
                          {sectorLabel(emp.sector, t)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink">
                        {formatDecimal(emp.fte)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums font-semibold text-ink">
                        {formatMoney(emp.gross_salary, emp.currency)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={employeeStatusTone(emp.status)}>
                          {employeeStatusLabel(emp.status, t)}
                        </Badge>
                      </td>
                      <td className="px-5 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {canDraft && (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => openEditEmployee(emp)}
                              title={t('Edit Employee')}
                            >
                              <IconEdit size={14} />
                              {t('Edit')}
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setEmasEmp(emp)}
                            title={t('ƏMAS JSON')}
                          >
                            <IconCode size={14} />
                            {t('ƏMAS JSON')}
                          </Button>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setOrderEmp(emp)}
                            title={t('Order PDF')}
                          >
                            <IconFileTypePdf size={14} />
                            {t('Order PDF')}
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <Pagination
          total={totalEmployees}
          limit={PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
          prevLabel={t('Previous')}
          nextLabel={t('Next')}
        />
      </Card>

      {/* Create Department Modal */}
      <Modal
        open={deptModalOpen}
        onClose={() => setDeptModalOpen(false)}
        title={t('New Department')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createDepartment.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <Field label={t('Code')} required>
            <Input
              required
              placeholder="ENG"
              value={deptCode}
              onChange={(e) => setDeptCode(e.target.value)}
            />
          </Field>
          <Field label={t('Name')} required>
            <Input
              required
              placeholder="Engineering"
              value={deptName}
              onChange={(e) => setDeptName(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setDeptModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createDepartment.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Create Position Modal */}
      <Modal open={posModalOpen} onClose={() => setPosModalOpen(false)} title={t('New Position')}>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            createPosition.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Code')} required>
              <Input
                required
                placeholder="SWE-SR"
                value={posCode}
                onChange={(e) => setPosCode(e.target.value)}
              />
            </Field>
            <Field label={t('Department (optional)')}>
              <Select value={posDeptId} onChange={(e) => setPosDeptId(e.target.value)}>
                <option value="">— {t('No department')} —</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.code} · {d.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label={t('Title')} required>
            <Input
              required
              placeholder="Senior Software Engineer"
              value={posTitle}
              onChange={(e) => setPosTitle(e.target.value)}
            />
          </Field>
          <div className="grid grid-cols-3 gap-3">
            <Field label={t('FTE Units')} required>
              <Input
                required
                className="tabular-nums"
                value={posFte}
                onChange={(e) => setPosFte(e.target.value)}
              />
            </Field>
            <Field label={t('Base Salary')} required>
              <Input
                required
                className="tabular-nums"
                value={posBaseSalary}
                onChange={(e) => setPosBaseSalary(e.target.value)}
              />
            </Field>
            <Field label={t('Currency')} required>
              <Input
                required
                maxLength={3}
                value={posCurrency}
                onChange={(e) => setPosCurrency(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setPosModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={createPosition.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Create / Edit Employee Modal */}
      <Modal
        open={empModalOpen}
        onClose={() => {
          setEmpModalOpen(false);
          setEditingEmp(null);
        }}
        title={editingEmp ? t('Edit Employee') : t('New Employee')}
        size="lg"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            if (editingEmp) {
              updateEmployee.mutate();
            } else {
              createEmployee.mutate();
            }
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('Employee Code')} required>
              <Input
                required
                disabled={Boolean(editingEmp)}
                placeholder="EMP-001"
                value={empCode}
                onChange={(e) => setEmpCode(e.target.value)}
              />
            </Field>
            <div className="sm:col-span-2">
              <Field label={t('Full Name')} required>
                <Input
                  required
                  placeholder="Elvin Mammadov"
                  value={empFullName}
                  onChange={(e) => setEmpFullName(e.target.value)}
                />
              </Field>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Department (optional)')}>
              <Select value={empDeptId} onChange={(e) => setEmpDeptId(e.target.value)}>
                <option value="">— {t('No department')} —</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.code} · {d.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={t('Position (optional)')}>
              <Select
                value={empPosId}
                onChange={(e) => {
                  const id = e.target.value;
                  setEmpPosId(id);
                  if (!editingEmp && id) {
                    const pos = posById.get(id);
                    if (pos) {
                      setEmpGrossSalary(pos.base_salary);
                      setEmpCurrency(pos.currency);
                      if (pos.department_id && !empDeptId) {
                        setEmpDeptId(pos.department_id);
                      }
                    }
                  }
                }}
              >
                <option value="">— {t('No position')} —</option>
                {positions.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.code} · {p.title} ({formatMoney(p.base_salary, p.currency)})
                  </option>
                ))}
              </Select>
            </Field>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('FIN Code')}>
              <Input
                maxLength={14}
                className="font-mono uppercase"
                placeholder="5ABC123"
                value={empFin}
                onChange={(e) => setEmpFin(e.target.value)}
              />
            </Field>
            {!editingEmp && (
              <>
                <Field label={t('ID Card Number')}>
                  <Input
                    placeholder="AZE12345678"
                    value={empIdCard}
                    onChange={(e) => setEmpIdCard(e.target.value)}
                  />
                </Field>
                <Field label={t('SSN Number')}>
                  <Input
                    className="font-mono"
                    placeholder="1234567890123"
                    value={empSsn}
                    onChange={(e) => setEmpSsn(e.target.value)}
                  />
                </Field>
              </>
            )}
            <div className={editingEmp ? 'sm:col-span-2' : 'sm:col-span-3'}>
              <Field label={t('Bank IBAN')}>
                <Input
                  className="font-mono uppercase"
                  placeholder="AZ21NABZ00000000137010001944"
                  value={empIban}
                  onChange={(e) => setEmpIban(e.target.value)}
                />
              </Field>
            </div>
          </div>

          {!editingEmp && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <Field label={t('Email')}>
                <Input
                  type="email"
                  value={empEmail}
                  onChange={(e) => setEmpEmail(e.target.value)}
                />
              </Field>
              <Field label={t('Phone')}>
                <Input
                  placeholder="+994 50 000 00 00"
                  value={empPhone}
                  onChange={(e) => setEmpPhone(e.target.value)}
                />
              </Field>
              <Field label={t('Address')}>
                <Input value={empAddress} onChange={(e) => setEmpAddress(e.target.value)} />
              </Field>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <Field label={t('Sector')} required>
              <Select
                value={empSector}
                onChange={(e) => setEmpSector(e.target.value as EmployeeSector)}
              >
                <option value="private_non_oil">{t('Private Non-Oil')}</option>
                <option value="state_oil">{t('State / Oil-Gas')}</option>
              </Select>
            </Field>
            <Field label={t('Gross Salary')} required>
              <Input
                required
                className="tabular-nums"
                value={empGrossSalary}
                onChange={(e) => setEmpGrossSalary(e.target.value)}
              />
            </Field>
            <Field label={t('FTE')} required>
              <Input
                required
                className="tabular-nums"
                value={empFte}
                onChange={(e) => setEmpFte(e.target.value)}
              />
            </Field>
            <Field label={t('Tax Exemption (AZN)')}>
              <Input
                className="tabular-nums"
                value={empTaxExemption}
                onChange={(e) => setEmpTaxExemption(e.target.value)}
              />
            </Field>
          </div>

          {!editingEmp ? (
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
              <Field label={t('Contract Type')} required>
                <Select
                  value={empContractType}
                  onChange={(e) => setEmpContractType(e.target.value as ContractType)}
                >
                  <option value="indefinite">{t('Indefinite')}</option>
                  <option value="fixed_term">{t('Fixed-Term')}</option>
                </Select>
              </Field>
              <Field label={t('Workplace Type')} required>
                <Select
                  value={empWorkPlaceType}
                  onChange={(e) => setEmpWorkPlaceType(e.target.value as WorkPlaceType)}
                >
                  <option value="primary">{t('Primary Workplace')}</option>
                  <option value="secondary">{t('Secondary Workplace')}</option>
                </Select>
              </Field>
              <Field label={t('Currency')} required>
                <Input
                  required
                  maxLength={3}
                  value={empCurrency}
                  onChange={(e) => setEmpCurrency(e.target.value)}
                />
              </Field>
              <Field label={t('Hire Date')} required>
                <Input
                  type="date"
                  required
                  value={empHireDate}
                  onChange={(e) => setEmpHireDate(e.target.value)}
                />
              </Field>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label={t('Status')} required>
                <Select
                  value={empStatus}
                  onChange={(e) => setEmpStatus(e.target.value as EmployeeStatus)}
                >
                  <option value="active">{t('Active')}</option>
                  <option value="on_leave">{t('On Leave')}</option>
                  <option value="terminated">{t('Terminated')}</option>
                </Select>
              </Field>
              <Field label={t('Termination Date')}>
                <Input
                  type="date"
                  value={empTermDate}
                  onChange={(e) => setEmpTermDate(e.target.value)}
                />
              </Field>
            </div>
          )}

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button
              onClick={() => {
                setEmpModalOpen(false);
                setEditingEmp(null);
              }}
            >
              {t('Cancel')}
            </Button>
            <Button
              type="submit"
              variant="primary"
              disabled={createEmployee.isPending || updateEmployee.isPending}
            >
              {editingEmp ? t('Save') : t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* ƏMAS JSON Payload Modal */}
      <Modal
        open={Boolean(emasEmp)}
        onClose={() => setEmasEmp(null)}
        title={
          emasEmp
            ? `${t('ƏMAS Contract Payload (e-Sosial)')} · ${emasEmp.full_name}`
            : t('ƏMAS Contract Payload (e-Sosial)')
        }
        size="lg"
      >
        <div className="space-y-3.5">
          {emasQ.isError && (
            <QueryError
              error={emasQ.error}
              onRetry={() => void emasQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}
          {emasQ.isLoading ? (
            <div className="py-10 text-center text-xs text-ink-muted">{t('Processing…')}</div>
          ) : (
            emasQ.data && (
              <>
                <div className="flex items-center justify-end gap-2">
                  <Button size="sm" variant="secondary" onClick={() => void copyEmasJson()}>
                    <IconCopy size={14} />
                    {t('Copy JSON')}
                  </Button>
                  <Button size="sm" variant="primary" onClick={downloadEmasJson}>
                    <IconDownload size={14} />
                    {t('Download JSON')}
                  </Button>
                </div>
                <pre className="rounded-md border border-border bg-surface-subtle p-4 text-xs font-mono text-ink overflow-x-auto max-h-[55vh]">
                  {emasJsonString}
                </pre>
              </>
            )
          )}
          <div className="flex justify-end pt-3 border-t border-border">
            <Button onClick={() => setEmasEmp(null)}>{t('Close')}</Button>
          </div>
        </div>
      </Modal>

      {/* Employment Order PDF Modal */}
      <Modal
        open={Boolean(orderEmp)}
        onClose={() => setOrderEmp(null)}
        title={
          orderEmp ? `${t('Employment Order PDF')} · ${orderEmp.full_name}` : t('Employment Order PDF')
        }
      >
        {orderEmp && (
          <div className="space-y-3.5">
            <p className="text-xs text-ink-muted">
              {t('Select the official Azerbaijan HR order type to generate and open as PDF.')}
            </p>
            <div className="space-y-2">
              {(
                [
                  {
                    kind: 'hire',
                    title: t('Hire Order'),
                    desc: t('Official employment hire order (Əmək Məcəlləsi).'),
                  },
                  {
                    kind: 'transfer',
                    title: t('Transfer Order'),
                    desc: t('Position or department transfer order.'),
                  },
                  {
                    kind: 'termination',
                    title: t('Termination Order'),
                    desc: t('Employment contract termination order.'),
                  },
                ] as const
              ).map((item) => (
                <a
                  key={item.kind}
                  href={`/api/v1/hr/employees/${encodeURIComponent(orderEmp.id)}/order.pdf?order_kind=${item.kind}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center justify-between gap-3 rounded-md border border-border bg-surface p-3.5 hover:bg-surface-subtle hover:border-primary/40 transition-colors"
                >
                  <div>
                    <div className="text-sm font-medium text-ink">{item.title}</div>
                    <div className="text-xs text-ink-muted mt-0.5">{item.desc}</div>
                  </div>
                  <span className="inline-flex items-center gap-1 h-8 px-2.5 rounded-md border border-border bg-surface-subtle text-xs font-medium text-primary shrink-0">
                    <IconFileTypePdf size={15} />
                    PDF
                  </span>
                </a>
              ))}
            </div>
            <div className="flex justify-end pt-3 border-t border-border">
              <Button onClick={() => setOrderEmp(null)}>{t('Close')}</Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 2: Timesheets (İş Vaxtı Tabeli)                                        */
/* -------------------------------------------------------------------------- */

function TimesheetsTab({
  activeCompanyId,
  canDraft,
}: {
  activeCompanyId: string;
  canDraft: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();

  const [year, setYear] = useState(defaultHrYear);
  const [month, setMonth] = useState(defaultHrMonth);
  const [modalOpen, setModalOpen] = useState(false);
  const [formError, setFormError] = useState('');

  // Upsert form state
  const [tsEmployeeId, setTsEmployeeId] = useState('');
  const [tsNorm, setTsNorm] = useState('22');
  const [tsWorked, setTsWorked] = useState('22');
  const [tsOvertime, setTsOvertime] = useState('0');
  const [tsVacation, setTsVacation] = useState('0');
  const [tsSickEr, setTsSickEr] = useState('0');
  const [tsSickDsmf, setTsSickDsmf] = useState('0');
  const [tsUnpaid, setTsUnpaid] = useState('0');
  const [tsBonus, setTsBonus] = useState('0');
  const [tsDeduction, setTsDeduction] = useState('0');
  const [tsNotes, setTsNotes] = useState('');

  const calendarQ = useQuery({
    queryKey: ['localization', 'AZ', 'production-calendar', year, month],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/localization/AZ/production-calendar', {
        params: { query: { year, month } },
      });
      if (error) throw error;
      return data;
    },
  });

  const employeesQ = useQuery({
    queryKey: ['hr', 'employees', 'for-timesheets', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/hr/employees', {
        params: { query: { company_id: activeCompanyId, limit: 100, offset: 0 } },
      });
      if (error) throw error;
      return data.items;
    },
  });

  const timesheetsQ = useQuery({
    queryKey: ['hr', 'timesheets', activeCompanyId, year, month],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/hr/timesheets', {
        params: { query: { company_id: activeCompanyId, year, month } },
      });
      if (error) throw error;
      return data;
    },
  });

  const upsertTimesheet = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.PUT('/api/v1/hr/timesheets', {
        body: {
          company_id: activeCompanyId,
          employee_id: tsEmployeeId,
          year,
          month,
          work_days_norm: Math.max(1, Number.parseInt(tsNorm, 10) || 22),
          worked_days: Math.max(0, Number.parseInt(tsWorked, 10) || 0),
          overtime_hours: tsOvertime.trim() || '0',
          vacation_days: Math.max(0, Number.parseInt(tsVacation, 10) || 0),
          sick_days_employer: Math.max(0, Number.parseInt(tsSickEr, 10) || 0),
          sick_days_dsmf: Math.max(0, Number.parseInt(tsSickDsmf, 10) || 0),
          unpaid_leave_days: Math.max(0, Number.parseInt(tsUnpaid, 10) || 0),
          bonus_amount: tsBonus.trim() || '0',
          deduction_amount: tsDeduction.trim() || '0',
          notes: tsNotes.trim() || null,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['hr', 'timesheets'] });
      setModalOpen(false);
      toast.success(t('Timesheet saved.'));
    },
    onError: (err) => setFormError(extractErrorMessage(err)),
  });

  const calendar = calendarQ.data;
  const employees = employeesQ.data ?? [];
  const timesheets = timesheetsQ.data ?? [];
  const tsByEmployeeId = new Map<string, TimesheetOut>(timesheets.map((ts) => [ts.employee_id, ts]));

  function openTimesheetModal(employeeId: string, existing?: TimesheetOut) {
    setFormError('');
    const defaultNorm = String(calendar?.working_days ?? 22);
    setTsEmployeeId(employeeId);
    setTsNorm(existing ? String(existing.work_days_norm) : defaultNorm);
    setTsWorked(existing ? String(existing.worked_days) : defaultNorm);
    setTsOvertime(existing ? existing.overtime_hours : '0');
    setTsVacation(existing ? String(existing.vacation_days) : '0');
    setTsSickEr(existing ? String(existing.sick_days_employer) : '0');
    setTsSickDsmf(existing ? String(existing.sick_days_dsmf) : '0');
    setTsUnpaid(existing ? String(existing.unpaid_leave_days) : '0');
    setTsBonus(existing ? existing.bonus_amount : '0');
    setTsDeduction(existing ? existing.deduction_amount : '0');
    setTsNotes(existing?.notes ?? '');
    setModalOpen(true);
  }

  return (
    <div className="space-y-5">
      {/* AZ Production Calendar */}
      <Card>
        <CardHeader
          title={t('AZ Production Calendar')}
          subtitle={t(
            'Official working days norm and statutory public holidays for the selected month.',
          )}
          action={
            <div className="flex items-center gap-2">
              <Select
                aria-label={t('Year')}
                className="h-8 w-24 text-xs"
                value={year}
                onChange={(e) => setYear(Number(e.target.value))}
              >
                {[2026, 2027, 2028, 2029, 2030].map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </Select>
              <Select
                aria-label={t('Month')}
                className="h-8 w-36 text-xs"
                value={month}
                onChange={(e) => setMonth(Number(e.target.value))}
              >
                {MONTHS.map((m) => (
                  <option key={m.value} value={m.value}>
                    {String(m.value).padStart(2, '0')} · {t(m.label)}
                  </option>
                ))}
              </Select>
            </div>
          }
        />
        {calendarQ.isError && (
          <QueryError
            error={calendarQ.error}
            onRetry={() => void calendarQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {calendar && (
          <div className="p-5 flex flex-wrap items-start justify-between gap-4">
            <div className="rounded-md border border-primary/30 bg-primary-soft/40 px-4 py-3 min-w-[180px]">
              <div className="text-[11px] font-medium text-ink-muted">
                {t('Working Days Norm')}
              </div>
              <div className="mt-1 text-2xl font-semibold tabular-nums text-primary">
                {calendar.working_days}{' '}
                <span className="text-xs font-normal text-ink-muted">{t('working days')}</span>
              </div>
            </div>
            <div className="flex-1 min-w-[240px]">
              <div className="text-xs font-medium text-ink mb-2">
                {t('Public Holidays')} ({calendar.holidays.length})
              </div>
              {calendar.holidays.length === 0 ? (
                <p className="text-xs text-ink-muted">{t('No public holidays in this month.')}</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {calendar.holidays.map((h) => (
                    <Badge key={h} tone="warning">
                      {h}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Card>

      {/* Monthly Timesheets Table */}
      <Card>
        <CardHeader
          title={`${t('Monthly Timesheets')} · ${year}-${String(month).padStart(2, '0')}`}
          subtitle={t(
            'Track worked days, vacation, employer/DSMF sick leave, unpaid leave, bonuses, and deductions.',
          )}
          action={
            canDraft &&
            employees.length > 0 && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  const firstEmp = employees[0];
                  openTimesheetModal(firstEmp.id, tsByEmployeeId.get(firstEmp.id));
                }}
              >
                <IconPlus size={14} />
                {t('Record Timesheet')}
              </Button>
            )
          }
        />

        {(timesheetsQ.isError || employeesQ.isError) && (
          <QueryError
            error={timesheetsQ.error ?? employeesQ.error}
            onRetry={() => {
              void timesheetsQ.refetch();
              void employeesQ.refetch();
            }}
            retryLabel={t('Retry')}
          />
        )}

        {employees.length === 0 && !employeesQ.isLoading ? (
          <EmptyState
            title={t('No employees yet')}
            description={t(
              'Add employees with FIN, SSN, IBAN, and AZ tax sector to run monthly payroll.',
            )}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-5 py-2.5">{t('Employee')}</th>
                  <th className="px-4 py-2.5">{t('Status')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Norm / Worked')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Overtime (hrs)')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Vacation Days')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Sick (Er / DSMF)')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Unpaid Leave')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Bonus')}</th>
                  <th className="px-4 py-2.5 text-right">{t('Deduction')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-sm">
                {employees.map((emp) => {
                  const ts = tsByEmployeeId.get(emp.id);
                  return (
                    <tr key={emp.id} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <div className="font-medium text-ink">{emp.full_name}</div>
                        <div className="text-xs text-ink-muted font-mono">{emp.employee_code}</div>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={ts ? 'success' : 'neutral'}>
                          {ts ? t('Recorded') : t('Not recorded')}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink">
                        {ts ? `${ts.worked_days} / ${ts.work_days_norm}` : `— / ${calendar?.working_days ?? 22}`}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink-muted">
                        {ts ? formatDecimal(ts.overtime_hours) : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink-muted">
                        {ts ? ts.vacation_days : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink-muted">
                        {ts ? `${ts.sick_days_employer} / ${ts.sick_days_dsmf}` : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-ink-muted">
                        {ts ? ts.unpaid_leave_days : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-success font-medium">
                        {ts ? formatMoney(ts.bonus_amount, emp.currency) : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-xs text-danger font-medium">
                        {ts ? formatMoney(ts.deduction_amount, emp.currency) : '—'}
                      </td>
                      <td className="px-5 py-3 text-right">
                        {canDraft && (
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => openTimesheetModal(emp.id, ts)}
                          >
                            <IconEdit size={14} />
                            {ts ? t('Edit') : t('Record')}
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Upsert Timesheet Modal */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={`${t('Edit Timesheet')} · ${year}-${String(month).padStart(2, '0')}`}
        size="lg"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setFormError('');
            upsertTimesheet.mutate();
          }}
          className="space-y-3.5"
        >
          {formError && <Alert>{formError}</Alert>}
          <Field label={t('Employee')} required>
            <Select
              required
              value={tsEmployeeId}
              onChange={(e) => {
                const id = e.target.value;
                setTsEmployeeId(id);
                const existing = tsByEmployeeId.get(id);
                const defaultNorm = String(calendar?.working_days ?? 22);
                setTsNorm(existing ? String(existing.work_days_norm) : defaultNorm);
                setTsWorked(existing ? String(existing.worked_days) : defaultNorm);
                setTsOvertime(existing ? existing.overtime_hours : '0');
                setTsVacation(existing ? String(existing.vacation_days) : '0');
                setTsSickEr(existing ? String(existing.sick_days_employer) : '0');
                setTsSickDsmf(existing ? String(existing.sick_days_dsmf) : '0');
                setTsUnpaid(existing ? String(existing.unpaid_leave_days) : '0');
                setTsBonus(existing ? existing.bonus_amount : '0');
                setTsDeduction(existing ? existing.deduction_amount : '0');
                setTsNotes(existing?.notes ?? '');
              }}
            >
              {employees.map((emp) => (
                <option key={emp.id} value={emp.id}>
                  {emp.employee_code} · {emp.full_name}
                </option>
              ))}
            </Select>
          </Field>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <Field label={t('Working Days Norm')} required>
              <Input
                type="number"
                min={1}
                max={31}
                required
                className="tabular-nums"
                value={tsNorm}
                onChange={(e) => setTsNorm(e.target.value)}
              />
            </Field>
            <Field label={t('Worked Days')} required>
              <Input
                type="number"
                min={0}
                max={31}
                required
                className="tabular-nums"
                value={tsWorked}
                onChange={(e) => setTsWorked(e.target.value)}
              />
            </Field>
            <Field label={t('Overtime (hrs)')}>
              <Input
                className="tabular-nums"
                value={tsOvertime}
                onChange={(e) => setTsOvertime(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Field label={t('Vacation Days')}>
              <Input
                type="number"
                min={0}
                max={31}
                className="tabular-nums"
                value={tsVacation}
                onChange={(e) => setTsVacation(e.target.value)}
              />
            </Field>
            <Field label={t('Sick Days (Employer)')}>
              <Input
                type="number"
                min={0}
                max={31}
                className="tabular-nums"
                value={tsSickEr}
                onChange={(e) => setTsSickEr(e.target.value)}
              />
            </Field>
            <Field label={t('Sick Days (DSMF)')}>
              <Input
                type="number"
                min={0}
                max={31}
                className="tabular-nums"
                value={tsSickDsmf}
                onChange={(e) => setTsSickDsmf(e.target.value)}
              />
            </Field>
            <Field label={t('Unpaid Leave Days')}>
              <Input
                type="number"
                min={0}
                max={31}
                className="tabular-nums"
                value={tsUnpaid}
                onChange={(e) => setTsUnpaid(e.target.value)}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t('Bonus')}>
              <Input
                className="tabular-nums"
                value={tsBonus}
                onChange={(e) => setTsBonus(e.target.value)}
              />
            </Field>
            <Field label={t('Deduction')}>
              <Input
                className="tabular-nums"
                value={tsDeduction}
                onChange={(e) => setTsDeduction(e.target.value)}
              />
            </Field>
          </div>

          <Field label={t('Notes')}>
            <Input value={tsNotes} onChange={(e) => setTsNotes(e.target.value)} />
          </Field>

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button onClick={() => setModalOpen(false)}>{t('Cancel')}</Button>
            <Button type="submit" variant="primary" disabled={upsertTimesheet.isPending}>
              {t('Save')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 3: Payroll Runs (Əməkhaqqı Cədvəli)                                    */
/* -------------------------------------------------------------------------- */

function PayrollRunsTab({
  activeCompanyId,
  canDraft,
  canPost,
}: {
  activeCompanyId: string;
  canDraft: boolean;
  canPost: boolean;
}) {
  const { t } = useT();
  const toast = useToast();
  const qc = useQueryClient();
  const approveConfirm = useConfirm<PayrollRunOut>();

  const initYear = defaultHrYear();
  const initMonth = defaultHrMonth();
  const [calcYear, setCalcYear] = useState(initYear);
  const [calcMonth, setCalcMonth] = useState(initMonth);
  const [payDate, setPayDate] = useState(() => endOfMonthIso(initYear, initMonth));
  const [expandedRunIds, setExpandedRunIds] = useState<Record<string, boolean>>({});
  const [calcError, setCalcError] = useState('');

  const runsQ = useQuery({
    queryKey: ['hr', 'payroll-runs', activeCompanyId],
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/hr/payroll-runs', {
        params: { query: { company_id: activeCompanyId } },
      });
      if (error) throw error;
      return data;
    },
  });

  const calculateRun = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST('/api/v1/hr/payroll-runs/calculate', {
        body: {
          company_id: activeCompanyId,
          year: calcYear,
          month: calcMonth,
          pay_date: payDate,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: (created) => {
      void qc.invalidateQueries({ queryKey: ['hr', 'payroll-runs'] });
      setExpandedRunIds((prev) => ({ ...prev, [created.id]: true }));
      toast.success(t('Payroll run calculated.'));
    },
    onError: (err) => setCalcError(extractErrorMessage(err)),
  });

  const approveRun = useMutation({
    mutationFn: async (runId: string) => {
      const { data, error } = await api.POST('/api/v1/hr/payroll-runs/{run_id}/approve', {
        params: { path: { run_id: runId } },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      approveConfirm.close();
      void qc.invalidateQueries({ queryKey: ['hr', 'payroll-runs'] });
      void qc.invalidateQueries({ queryKey: ['accounting'] });
      toast.success(t('Payroll run approved and posted to GL.'));
    },
    onError: (err) => {
      approveConfirm.close();
      toast.error(extractErrorMessage(err));
    },
  });

  const runs = runsQ.data ?? [];

  function toggleExpanded(runId: string, defaultOpen: boolean) {
    setExpandedRunIds((prev) => {
      const current = prev[runId] ?? defaultOpen;
      return { ...prev, [runId]: !current };
    });
  }

  return (
    <div className="space-y-5">
      {canDraft && (
        <Card>
          <CardHeader
            title={t('Calculate Monthly Payroll')}
            subtitle={t(
              'Calculates or recalculates a draft payroll run using effective-dated AZ 2026–2028 tax & social rules.',
            )}
          />
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              setCalcError('');
              calculateRun.mutate();
            }}
            className="p-5 space-y-3"
          >
            {calcError && <Alert>{calcError}</Alert>}
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-28">
                <Field label={t('Year')} required>
                  <Select
                    value={calcYear}
                    onChange={(e) => {
                      const nextYear = Number(e.target.value);
                      setCalcYear(nextYear);
                      setPayDate(endOfMonthIso(nextYear, calcMonth));
                    }}
                  >
                    {[2026, 2027, 2028, 2029, 2030].map((y) => (
                      <option key={y} value={y}>
                        {y}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
              <div className="w-40">
                <Field label={t('Month')} required>
                  <Select
                    value={calcMonth}
                    onChange={(e) => {
                      const nextMonth = Number(e.target.value);
                      setCalcMonth(nextMonth);
                      setPayDate(endOfMonthIso(calcYear, nextMonth));
                    }}
                  >
                    {MONTHS.map((m) => (
                      <option key={m.value} value={m.value}>
                        {String(m.value).padStart(2, '0')} · {t(m.label)}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
              <div className="w-44">
                <Field label={t('Pay Date')} required>
                  <Input
                    type="date"
                    required
                    value={payDate}
                    onChange={(e) => setPayDate(e.target.value)}
                  />
                </Field>
              </div>
              <Button type="submit" variant="primary" disabled={calculateRun.isPending}>
                <IconRefresh size={15} />
                {calculateRun.isPending ? t('Processing…') : t('Calculate Payroll')}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {runsQ.isError && (
        <QueryError
          error={runsQ.error}
          onRetry={() => void runsQ.refetch()}
          retryLabel={t('Retry')}
        />
      )}

      {runs.length === 0 && !runsQ.isLoading && !runsQ.isError ? (
        <Card>
          <EmptyState
            title={t('No payroll runs yet')}
            description={t(
              'Click "Calculate Payroll" above to generate a monthly payroll run for active employees.',
            )}
          />
        </Card>
      ) : (
        <div className="space-y-4">
          {runs.map((run, idx) => {
            const lines = run.lines ?? [];
            const defaultOpen = idx === 0;
            const isExpanded = expandedRunIds[run.id] ?? defaultOpen;
            const empSocialTotal = sumDecimals([
              run.total_dsmf_emp,
              run.total_its_emp,
              run.total_isi_emp,
            ]);
            const erSocialTotal = sumDecimals([
              run.total_dsmf_er,
              run.total_its_er,
              run.total_isi_er,
            ]);

            return (
              <Card key={run.id}>
                <div className="px-5 py-4 border-b border-border flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="font-mono text-sm font-semibold text-primary">
                      {run.run_number}
                    </span>
                    <Badge tone={runStatusTone(run.status)}>{runStatusLabel(run.status, t)}</Badge>
                    <span className="text-xs text-ink-muted tabular-nums">
                      {t('Period')}: {run.year}-{String(run.month).padStart(2, '0')} ·{' '}
                      {t('Pay Date')}: {run.pay_date} · {lines.length} {t('employees')}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {run.status === 'draft' && canPost && (
                      <Button
                        size="sm"
                        variant="primary"
                        onClick={() => approveConfirm.ask(run)}
                        disabled={approveRun.isPending}
                      >
                        <IconCheck size={14} />
                        {t('Approve Run')}
                      </Button>
                    )}
                    <a
                      href={`/api/v1/hr/payroll-runs/${encodeURIComponent(run.id)}/unified-declaration.xlsx`}
                      download
                      className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
                    >
                      <IconFileSpreadsheet size={14} />
                      {t('Vahid Bəyannamə XLSX')}
                    </a>
                    <a
                      href={`/api/v1/hr/payroll-runs/${encodeURIComponent(run.id)}/bank-registry.csv`}
                      download
                      className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
                    >
                      <IconFileTypeCsv size={14} />
                      {t('Bank Registry CSV')}
                    </a>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => toggleExpanded(run.id, defaultOpen)}
                    >
                      {isExpanded ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                      {isExpanded ? t('Hide Lines') : t('Show Lines')}
                    </Button>
                  </div>
                </div>

                {/* Run KPI Strip */}
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 p-4 bg-surface-subtle/30 border-b border-border text-xs">
                  <div>
                    <div className="text-ink-muted">{t('Total Gross')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-ink">
                      {formatMoney(run.total_gross, run.currency)}
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('Income Tax')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-danger">
                      {formatMoney(run.total_income_tax, run.currency)}
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('Employee Social')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-warning">
                      {formatMoney(empSocialTotal, run.currency)}
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('Employer Social')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-ink">
                      {formatMoney(erSocialTotal, run.currency)}
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('Total Net')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-success">
                      {formatMoney(run.total_net, run.currency)}
                    </div>
                  </div>
                  <div>
                    <div className="text-ink-muted">{t('Employer Cost')}</div>
                    <div className="mt-1 text-sm font-semibold tabular-nums text-primary">
                      {formatMoney(run.total_employer_cost, run.currency)}
                    </div>
                  </div>
                </div>

                {/* Expanded Payroll Lines */}
                {isExpanded && (
                  <div className="overflow-x-auto">
                    {lines.length === 0 ? (
                      <EmptyState title={t('No records found')} />
                    ) : (
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                            <th className="px-5 py-2.5">{t('Employee')}</th>
                            <th className="px-4 py-2.5 text-right">{t('Gross Total')}</th>
                            <th className="px-4 py-2.5 text-right">{t('Income Tax')}</th>
                            <th className="px-4 py-2.5 text-right">{t('DSMF (Emp / Er)')}</th>
                            <th className="px-4 py-2.5 text-right">{t('İTS (Emp / Er)')}</th>
                            <th className="px-4 py-2.5 text-right">{t('İSİ (Emp / Er)')}</th>
                            <th className="px-4 py-2.5 text-right">{t('Net Salary')}</th>
                            <th className="px-4 py-2.5 text-right">{t('Employer Cost')}</th>
                            <th className="px-5 py-2.5 text-right">{t('Actions')}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border text-sm">
                          {lines.map((line) => (
                            <tr key={line.id} className="hover:bg-surface-subtle/60">
                              <td className="px-5 py-3">
                                <div className="font-medium text-ink">{line.employee_name}</div>
                                <div className="flex items-center gap-1.5 mt-0.5 text-[11px] text-ink-muted">
                                  {line.fin_code && (
                                    <span className="font-mono">{line.fin_code}</span>
                                  )}
                                  <Badge
                                    tone={line.sector === 'state_oil' ? 'warning' : 'primary'}
                                  >
                                    {sectorLabel(line.sector, t)}
                                  </Badge>
                                </div>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums">
                                <div className="font-medium text-ink">
                                  {formatMoney(line.gross_total, run.currency)}
                                </div>
                                <div className="text-[11px] text-ink-muted">
                                  {t('Prorated')}: {formatDecimal(line.prorated_gross)}
                                  {parseDecimalScaled(line.bonus_amount) > 0n &&
                                    ` · ${t('Bonus')}: ${formatDecimal(line.bonus_amount)}`}
                                  {parseDecimalScaled(line.vacation_pay) > 0n &&
                                    ` · ${t('Vacation')}: ${formatDecimal(line.vacation_pay)}`}
                                  {parseDecimalScaled(line.sick_pay_employer) > 0n &&
                                    ` · ${t('Sick')}: ${formatDecimal(line.sick_pay_employer)}`}
                                </div>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-danger font-medium">
                                {formatMoney(line.income_tax, run.currency)}
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-xs">
                                <div className="text-ink">{formatDecimal(line.dsmf_employee)}</div>
                                <div className="text-ink-muted">{formatDecimal(line.dsmf_employer)}</div>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-xs">
                                <div className="text-ink">{formatDecimal(line.its_employee)}</div>
                                <div className="text-ink-muted">{formatDecimal(line.its_employer)}</div>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-xs">
                                <div className="text-ink">{formatDecimal(line.isi_employee)}</div>
                                <div className="text-ink-muted">{formatDecimal(line.isi_employer)}</div>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums font-semibold text-success">
                                {formatMoney(line.net_salary, run.currency)}
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums font-medium text-primary">
                                {formatMoney(line.employer_total_cost, run.currency)}
                              </td>
                              <td className="px-5 py-3 text-right">
                                <a
                                  href={`/api/v1/hr/payroll-lines/${encodeURIComponent(line.id)}/payslip.pdf`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  title={t('Payslip PDF')}
                                  className="inline-flex items-center gap-1 h-8 px-2.5 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
                                >
                                  <IconFileTypePdf size={14} />
                                  {t('Payslip PDF')}
                                </a>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}

      <ConfirmDialog
        open={approveConfirm.target !== null}
        title={t('Approve Payroll Run')}
        message={
          approveConfirm.target ? (
            <div className="space-y-2">
              <p>
                {t(
                  'Are you sure you want to approve this payroll run? It will be locked and Auto-GL payroll accrual journal entries (721 → 533 / 521 / 522) will be posted.',
                )}
              </p>
              <div className="rounded-md border border-border bg-surface-subtle px-3 py-2 text-xs font-mono text-ink">
                {approveConfirm.target.run_number} · {t('Total Net')}:{' '}
                {formatMoney(approveConfirm.target.total_net, approveConfirm.target.currency)} ·{' '}
                {t('Employer Cost')}:{' '}
                {formatMoney(
                  approveConfirm.target.total_employer_cost,
                  approveConfirm.target.currency,
                )}
              </div>
            </div>
          ) : null
        }
        confirmLabel={t('Approve Run')}
        variant="primary"
        loading={approveRun.isPending}
        onConfirm={() => {
          if (approveConfirm.target) approveRun.mutate(approveConfirm.target.id);
        }}
        onCancel={approveConfirm.close}
      />
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Tab 4: 2026–2028 Payroll Calculator (Əməkhaqqı Kalkulyatoru)               */
/* -------------------------------------------------------------------------- */

interface CalcParams {
  gross_salary: string;
  tax_year: number;
  sector: EmployeeSector;
  is_primary_workplace: boolean;
  tax_exemption_azn: string;
  other_deductions: string;
}

function PayrollCalculatorTab() {
  const { t } = useT();

  const [grossInput, setGrossInput] = useState('2500');
  const [taxYearInput, setTaxYearInput] = useState<number>(2026);
  const [sectorInput, setSectorInput] = useState<EmployeeSector>('private_non_oil');
  const [primaryInput, setPrimaryInput] = useState(true);
  const [exemptionInput, setExemptionInput] = useState('0');
  const [otherDedInput, setOtherDedInput] = useState('0');

  const [submitted, setSubmitted] = useState<CalcParams>({
    gross_salary: '2500',
    tax_year: 2026,
    sector: 'private_non_oil',
    is_primary_workplace: true,
    tax_exemption_azn: '0',
    other_deductions: '0',
  });

  const previewQ = useQuery({
    queryKey: ['localization', 'AZ', 'payroll-preview', submitted],
    queryFn: async () => {
      const years = [2026, 2027, 2028] as const;
      const oppositeSector: EmployeeSector =
        submitted.sector === 'private_non_oil' ? 'state_oil' : 'private_non_oil';

      const [yearResults, oppositeResult] = await Promise.all([
        Promise.all(
          years.map(async (yr) => {
            const { data, error } = await api.POST('/api/v1/localization/AZ/payroll-preview', {
              body: {
                gross_salary: submitted.gross_salary,
                tax_year: yr,
                sector: submitted.sector,
                is_primary_workplace: submitted.is_primary_workplace,
                tax_exemption_azn: submitted.tax_exemption_azn,
                other_deductions: submitted.other_deductions,
              },
            });
            if (error) throw error;
            return data;
          }),
        ),
        (async () => {
          const { data, error } = await api.POST('/api/v1/localization/AZ/payroll-preview', {
            body: {
              gross_salary: submitted.gross_salary,
              tax_year: submitted.tax_year,
              sector: oppositeSector,
              is_primary_workplace: submitted.is_primary_workplace,
              tax_exemption_azn: submitted.tax_exemption_azn,
              other_deductions: submitted.other_deductions,
            },
          });
          if (error) throw error;
          return data;
        })(),
      ]);

      const selected =
        yearResults.find((r) => r.tax_year === submitted.tax_year) ?? yearResults[0];
      return {
        selected,
        byYear: yearResults,
        oppositeSector: oppositeResult,
      };
    },
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitted({
      gross_salary: grossInput.trim() || '0',
      tax_year: taxYearInput,
      sector: sectorInput,
      is_primary_workplace: primaryInput,
      tax_exemption_azn: exemptionInput.trim() || '0',
      other_deductions: otherDedInput.trim() || '0',
    });
  }

  const result = previewQ.data;
  const selected = result?.selected;

  function totalEmpWithholdings(p: PayrollPreviewOut): string {
    return sumDecimals([
      p.income_tax,
      p.dsmf_employee,
      p.its_employee,
      p.isi_employee,
      p.other_deductions,
    ]);
  }

  function totalErContributions(p: PayrollPreviewOut): string {
    return sumDecimals([p.dsmf_employer, p.its_employer, p.isi_employer]);
  }

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title={t('AZ 2026–2028 Payroll Tax & Net Salary Calculator')}
          subtitle={t(
            'Instant comparison of 2026 (3%), 2027 (5%), and 2028 (7%) Private Non-Oil progressive tax transition vs State/Oil-Gas rules.',
          )}
        />
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
            <Field label={t('Gross Salary')} required>
              <Input
                required
                className="tabular-nums"
                value={grossInput}
                onChange={(e) => setGrossInput(e.target.value)}
              />
            </Field>
            <Field label={t('Tax Year')} required>
              <Select
                value={taxYearInput}
                onChange={(e) => setTaxYearInput(Number(e.target.value))}
              >
                <option value={2026}>2026 (3%)</option>
                <option value={2027}>2027 (5%)</option>
                <option value={2028}>2028 (7%)</option>
              </Select>
            </Field>
            <Field label={t('Sector')} required>
              <Select
                value={sectorInput}
                onChange={(e) => setSectorInput(e.target.value as EmployeeSector)}
              >
                <option value="private_non_oil">{t('Private Non-Oil')}</option>
                <option value="state_oil">{t('State / Oil-Gas')}</option>
              </Select>
            </Field>
            <Field label={t('Tax Exemption (AZN)')}>
              <Input
                className="tabular-nums"
                value={exemptionInput}
                onChange={(e) => setExemptionInput(e.target.value)}
              />
            </Field>
            <Field label={t('Other Deductions')}>
              <Input
                className="tabular-nums"
                value={otherDedInput}
                onChange={(e) => setOtherDedInput(e.target.value)}
              />
            </Field>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex items-center gap-2 text-xs text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={primaryInput}
                onChange={(e) => setPrimaryInput(e.target.checked)}
                className="rounded border-border-strong"
              />
              <span>{t('Primary workplace (200 AZN deduction applies in State/Oil)')}</span>
            </label>
            <Button type="submit" variant="primary" disabled={previewQ.isFetching}>
              <IconCalculator size={15} />
              {t('Calculate & Compare')}
            </Button>
          </div>
        </form>
      </Card>

      {previewQ.isError && (
        <QueryError
          error={previewQ.error}
          onRetry={() => void previewQ.refetch()}
          retryLabel={t('Retry')}
        />
      )}

      {selected && result && (
        <>
          {/* Selected Year Summary */}
          <Card>
            <CardHeader
              title={`${t('Selected Year Breakdown')} · ${selected.tax_year} (${sectorLabel(selected.sector, t)})`}
              action={
                <Badge tone="primary">
                  {t('Effective Employee Tax Rate')}:{' '}
                  {formatPct(totalEmpWithholdings(selected), selected.gross_total)}%
                </Badge>
              }
            />
            <div className="p-5 space-y-5">
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <div className="rounded-md border border-border bg-surface-subtle/50 p-3.5">
                  <div className="text-xs text-ink-muted">{t('Gross Total')}</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-ink">
                    {formatMoney(selected.gross_total, 'AZN')}
                  </div>
                </div>
                <div className="rounded-md border border-danger/30 bg-danger-soft/30 p-3.5">
                  <div className="text-xs text-ink-muted">{t('Total Employee Withholdings')}</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-danger">
                    {formatMoney(totalEmpWithholdings(selected), 'AZN')}
                  </div>
                </div>
                <div className="rounded-md border border-success/30 bg-success-soft/30 p-3.5">
                  <div className="text-xs text-ink-muted">{t('Net Salary')}</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-success">
                    {formatMoney(selected.net_salary, 'AZN')}
                  </div>
                </div>
                <div className="rounded-md border border-primary/30 bg-primary-soft/40 p-3.5">
                  <div className="text-xs text-ink-muted">{t('Employer Total Cost')}</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums text-primary">
                    {formatMoney(selected.employer_total_cost, 'AZN')}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
                <div className="rounded-md border border-border p-4 space-y-2.5">
                  <div className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                    {t('Employee Deductions')}
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('Income Tax')}</span>
                    <span className="font-medium tabular-nums text-danger">
                      {formatMoney(selected.income_tax, 'AZN')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('DSMF (Social Protection)')}</span>
                    <span className="tabular-nums text-ink">
                      {formatMoney(selected.dsmf_employee, 'AZN')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('İTS (Health Insurance)')}</span>
                    <span className="tabular-nums text-ink">
                      {formatMoney(selected.its_employee, 'AZN')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('İSİ (Unemployment Insurance)')}</span>
                    <span className="tabular-nums text-ink">
                      {formatMoney(selected.isi_employee, 'AZN')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('Other Deductions')}</span>
                    <span className="tabular-nums text-ink">
                      {formatMoney(selected.other_deductions, 'AZN')}
                    </span>
                  </div>
                </div>

                <div className="rounded-md border border-border p-4 space-y-2.5">
                  <div className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                    {t('Employer Contributions')}
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('DSMF (Social Protection)')}</span>
                    <span className="tabular-nums text-ink">
                      {formatMoney(selected.dsmf_employer, 'AZN')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('İTS (Health Insurance)')}</span>
                    <span className="tabular-nums text-ink">
                      {formatMoney(selected.its_employer, 'AZN')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-ink-muted">{t('İSİ (Unemployment Insurance)')}</span>
                    <span className="tabular-nums text-ink">
                      {formatMoney(selected.isi_employer, 'AZN')}
                    </span>
                  </div>
                  <div className="flex justify-between pt-2 border-t border-border font-semibold">
                    <span className="text-ink">{t('Total Employer Contributions')}</span>
                    <span className="tabular-nums text-primary">
                      {formatMoney(totalErContributions(selected), 'AZN')}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </Card>

          {/* 2026 vs 2027 vs 2028 Multi-Year Comparison Table */}
          <Card>
            <CardHeader
              title={t('2026 vs 2027 vs 2028 Transition Comparison')}
              subtitle={t(
                'Side-by-side comparison for the entered gross salary across AZ Tax Code transition years.',
              )}
            />
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    <th className="px-5 py-2.5">{t('Metric')}</th>
                    {result.byYear.map((yr) => (
                      <th key={yr.tax_year} className="px-4 py-2.5 text-right">
                        {yr.tax_year}{' '}
                        {submitted.sector === 'private_non_oil' &&
                          (yr.tax_year === 2026
                            ? '(3%)'
                            : yr.tax_year === 2027
                              ? '(5%)'
                              : '(7%)')}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-sm">
                  <tr>
                    <td className="px-5 py-2.5 text-ink-muted">{t('Gross Total')}</td>
                    {result.byYear.map((yr) => (
                      <td key={yr.tax_year} className="px-4 py-2.5 text-right tabular-nums">
                        {formatMoney(yr.gross_total, 'AZN')}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className="px-5 py-2.5 text-ink-muted">{t('Income Tax')}</td>
                    {result.byYear.map((yr) => (
                      <td
                        key={yr.tax_year}
                        className="px-4 py-2.5 text-right tabular-nums text-danger font-medium"
                      >
                        {formatMoney(yr.income_tax, 'AZN')}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className="px-5 py-2.5 text-ink-muted">{t('Total Employee Withholdings')}</td>
                    {result.byYear.map((yr) => (
                      <td key={yr.tax_year} className="px-4 py-2.5 text-right tabular-nums">
                        {formatMoney(totalEmpWithholdings(yr), 'AZN')}
                      </td>
                    ))}
                  </tr>
                  <tr className="bg-success-soft/20">
                    <td className="px-5 py-2.5 font-semibold text-ink">{t('Net Salary')}</td>
                    {result.byYear.map((yr) => (
                      <td
                        key={yr.tax_year}
                        className="px-4 py-2.5 text-right tabular-nums font-semibold text-success"
                      >
                        {formatMoney(yr.net_salary, 'AZN')}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className="px-5 py-2.5 text-ink-muted">
                      {t('Total Employer Contributions')}
                    </td>
                    {result.byYear.map((yr) => (
                      <td key={yr.tax_year} className="px-4 py-2.5 text-right tabular-nums">
                        {formatMoney(totalErContributions(yr), 'AZN')}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td className="px-5 py-2.5 font-semibold text-ink">{t('Employer Total Cost')}</td>
                    {result.byYear.map((yr) => (
                      <td
                        key={yr.tax_year}
                        className="px-4 py-2.5 text-right tabular-nums font-semibold text-primary"
                      >
                        {formatMoney(yr.employer_total_cost, 'AZN')}
                      </td>
                    ))}
                  </tr>
                </tbody>
              </table>
            </div>
          </Card>

          {/* Private Non-Oil vs State/Oil-Gas Comparison for Selected Year */}
          <Card>
            <CardHeader
              title={`${t('Private Non-Oil vs State/Oil-Gas (Selected Year)')} · ${selected.tax_year}`}
            />
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-surface-subtle text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    <th className="px-5 py-2.5">{t('Sector')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Income Tax')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Employee Social')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Net Salary')}</th>
                    <th className="px-4 py-2.5 text-right">{t('Employer Cost')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-sm">
                  {[selected, result.oppositeSector].map((row) => (
                    <tr key={row.sector} className="hover:bg-surface-subtle/60">
                      <td className="px-5 py-3">
                        <Badge tone={row.sector === 'state_oil' ? 'warning' : 'primary'}>
                          {sectorLabel(row.sector, t)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-danger font-medium">
                        {formatMoney(row.income_tax, 'AZN')}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums">
                        {formatMoney(
                          sumDecimals([row.dsmf_employee, row.its_employee, row.isi_employee]),
                          'AZN',
                        )}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums font-semibold text-success">
                        {formatMoney(row.net_salary, 'AZN')}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums font-semibold text-primary">
                        {formatMoney(row.employer_total_cost, 'AZN')}
                      </td>
                    </tr>
                  ))}
                  <tr className="bg-surface-subtle/40 text-xs">
                    <td className="px-5 py-2.5 font-medium text-ink-muted" colSpan={3}>
                      {t('Net Difference')} ({sectorLabel(selected.sector, t)} −{' '}
                      {sectorLabel(result.oppositeSector.sector, t)})
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums font-semibold text-ink">
                      {formatMoney(
                        subDecimals(selected.net_salary, result.oppositeSector.net_salary),
                        'AZN',
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums font-semibold text-ink">
                      {formatMoney(
                        subDecimals(
                          selected.employer_total_cost,
                          result.oppositeSector.employer_total_cost,
                        ),
                        'AZN',
                      )}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
