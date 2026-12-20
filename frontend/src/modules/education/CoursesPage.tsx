import {
  IconCalendarCheck,
  IconFileInvoice,
  IconPlus,
  IconUsersGroup,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import { useCompanies, usePartiesLookup } from '../../api/queries';
import type { components } from '../../api/schema';
import { formatMoney } from '../../components/money';
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  PageHeader,
  QueryError,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type CohortOut = components['schemas']['CohortOut'];
type CourseCategory = components['schemas']['CourseCreate']['category'];
type AttendanceStatus = components['schemas']['AttendanceMarkItem']['status'];

const CATEGORIES: readonly CourseCategory[] = [
  'ielts',
  'software',
  'accounting',
  'language',
  'sat',
  'other',
];

export function CoursesPage({
  permissions,
  activeCompanyId,
  onInvoiceCreated,
}: {
  permissions: string[];
  activeCompanyId: string | null;
  onInvoiceCreated: () => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('education.course.write');
  const canInvoice = permissions.includes('invoicing.invoice.write');

  const [catFilter, setCatFilter] = useState<'all' | CourseCategory>('all');
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  // Course modal
  const [courseOpen, setCourseOpen] = useState(false);
  const [cCode, setCCode] = useState('');
  const [cName, setCName] = useState('');
  const [cCat, setCCat] = useState<CourseCategory>('ielts');
  const [cWeeks, setCWeeks] = useState('12');
  const [cFee, setCFee] = useState('450.00');
  const [cCurrency, setCCurrency] = useState('AZN');
  const [cInst, setCInst] = useState('3');

  // Cohort modal
  const [cohortOpen, setCohortOpen] = useState(false);
  const [gCourseId, setGCourseId] = useState('');
  const [gCode, setGCode] = useState('');
  const [gName, setGName] = useState('');
  const [gInstructor, setGInstructor] = useState('');
  const [gRoom, setGRoom] = useState('');
  const [gSchedule, setGSchedule] = useState('');
  const [gCapacity, setGCapacity] = useState('15');

  // Roster & Attendance modals
  const [rosterCohort, setRosterCohort] = useState<CohortOut | null>(null);
  const [enrollStudentId, setEnrollStudentId] = useState('');
  const [enrollFee, setEnrollFee] = useState('');
  const [invoiceInstallment, setInvoiceInstallment] = useState<Record<string, string>>({});

  const [attCohort, setAttCohort] = useState<CohortOut | null>(null);
  const [sessionDate, setSessionDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [attDraft, setAttDraft] = useState<Record<string, AttendanceStatus>>({});

  const coursesQ = useQuery({
    queryKey: ['education', 'courses'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/courses');
      if (err) throw err;
      return data;
    },
  });

  const cohortsQ = useQuery({
    queryKey: ['education', 'cohorts'],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/cohorts');
      if (err) throw err;
      return data;
    },
  });

  const studentsQ = useQuery({
    queryKey: ['education', 'students', 'lookup'],
    enabled: permissions.includes('education.student.read'),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/students', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));
  const companiesQ = useCompanies(permissions.includes('core.company.read'));

  const activeCohortId = rosterCohort?.id ?? attCohort?.id ?? null;
  const enrollmentsQ = useQuery({
    queryKey: ['education', 'enrollments', activeCohortId],
    enabled: Boolean(activeCohortId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/enrollments', {
        params: { query: { cohort_id: activeCohortId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const attendanceQ = useQuery({
    queryKey: ['education', 'attendance', attCohort?.id, sessionDate],
    enabled: Boolean(attCohort),
    queryFn: async () => {
      const { data, error: err } = await api.GET(
        '/api/v1/education/cohorts/{cohort_id}/attendance',
        {
          params: { path: { cohort_id: attCohort!.id }, query: { session_date: sessionDate } },
        },
      );
      if (err) throw err;
      return data;
    },
  });

  const createCourse = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company first.');
      const { data, error: err } = await api.POST('/api/v1/education/courses', {
        body: {
          company_id: activeCompanyId,
          code: cCode.trim().toUpperCase(),
          name: cName.trim(),
          category: cCat,
          duration_weeks: Number(cWeeks) || 12,
          tuition_fee: cFee.trim(),
          currency: cCurrency.trim().toUpperCase(),
          installments_count: Number(cInst) || 1,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'courses'] });
      setCourseOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createCohort = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company first.');
      const { data, error: err } = await api.POST('/api/v1/education/cohorts', {
        body: {
          company_id: activeCompanyId,
          course_id: gCourseId,
          code: gCode.trim().toUpperCase(),
          name: gName.trim(),
          instructor_name: gInstructor.trim() || null,
          room: gRoom.trim() || null,
          schedule_text: gSchedule.trim() || null,
          capacity: Number(gCapacity) || 15,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'cohorts'] });
      setCohortOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const enrollStudent = useMutation({
    mutationFn: async () => {
      if (!rosterCohort) throw new Error('Select a cohort.');
      const { data, error: err } = await api.POST('/api/v1/education/enrollments', {
        body: {
          cohort_id: rosterCohort.id,
          student_id: enrollStudentId,
          agreed_fee: enrollFee.trim() || null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setEnrollStudentId('');
      setEnrollFee('');
      qc.invalidateQueries({ queryKey: ['education', 'enrollments', rosterCohort?.id] });
      qc.invalidateQueries({ queryKey: ['education', 'cohorts'] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createTuitionInvoice = useMutation({
    mutationFn: async ({
      enrollmentId,
      installmentNumber,
    }: {
      enrollmentId: string;
      installmentNumber: number | null;
    }) => {
      const { data, error: err } = await api.POST(
        '/api/v1/education/enrollments/{enrollment_id}/create-invoice',
        {
          params: { path: { enrollment_id: enrollmentId } },
          body: {
            installment_number: installmentNumber,
            tax_rate: '0',
          },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'enrollments'] });
      qc.invalidateQueries({ queryKey: ['invoicing'] });
      setRosterCohort(null);
      onInvoiceCreated();
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const saveAttendance = useMutation({
    mutationFn: async () => {
      if (!attCohort) throw new Error('Select a cohort.');
      const enrolled = enrollmentsQ.data ?? [];
      if (enrolled.length === 0) throw new Error('No students enrolled in this group.');
      const existingByStudent = new Map(
        (attendanceQ.data ?? []).map((a) => [a.student_id, a.status as AttendanceStatus]),
      );
      const entries = enrolled.map((e) => ({
        student_id: e.student_id,
        status: attDraft[e.student_id] ?? existingByStudent.get(e.student_id) ?? 'present',
      }));
      const { data, error: err } = await api.POST(
        '/api/v1/education/cohorts/{cohort_id}/attendance',
        {
          params: { path: { cohort_id: attCohort.id } },
          body: { session_date: sessionDate, entries },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'attendance', attCohort?.id] });
      setSuccessMsg(t('Attendance saved successfully.'));
      setAttCohort(null);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const allCourses = coursesQ.data ?? [];
  const filteredCourses =
    catFilter === 'all' ? allCourses : allCourses.filter((c) => c.category === catFilter);
  const cohorts = cohortsQ.data ?? [];
  const courseById = new Map(allCourses.map((c) => [c.id, c]));
  const studentById = new Map((studentsQ.data ?? []).map((s) => [s.id, s]));
  const partyById = new Map((partiesQ.data ?? []).map((p) => [p.id, p]));
  const activeCompany = (companiesQ.data ?? []).find((c) => c.id === activeCompanyId);
  const defaultCurrency = activeCompany?.currency ?? 'AZN';
  const anyModalOpen = courseOpen || cohortOpen || Boolean(rosterCohort) || Boolean(attCohort);

  function studentLabel(studentId: string): string {
    const st = studentById.get(studentId);
    if (!st) return studentId.slice(0, 8);
    const p = partyById.get(st.party_id);
    return `${st.reference} · ${p?.name ?? st.party_id.slice(0, 8)}`;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Education')}
        title={t('Courses & Groups')}
        actions={
          canWrite ? (
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setError('');
                  setGCourseId(allCourses[0]?.id ?? '');
                  setGCode('');
                  setGName('');
                  setGInstructor('');
                  setGRoom('');
                  setGSchedule('Mon / Wed / Fri 19:00-21:00');
                  setCohortOpen(true);
                }}
              >
                <IconPlus size={15} />
                {t('New Group')}
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  setError('');
                  setCCode('');
                  setCName('');
                  setCCurrency(defaultCurrency);
                  setCourseOpen(true);
                }}
              >
                <IconPlus size={15} />
                {t('New Course')}
              </Button>
            </div>
          ) : undefined
        }
      />

      {error && !anyModalOpen && <Alert>{error}</Alert>}
      {successMsg && <Alert tone="success">{successMsg}</Alert>}

      {/* Courses Catalog */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-border">
          <div className="text-sm font-semibold text-ink">{t('Courses Catalog')}</div>
          <div className="flex flex-wrap gap-1">
            {(['all', ...CATEGORIES] as const).map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setCatFilter(cat)}
                className={`px-2.5 py-1 rounded text-xs font-medium uppercase ${
                  catFilter === cat
                    ? 'bg-primary text-white'
                    : 'bg-canvas text-ink-muted hover:text-ink'
                }`}
              >
                {cat === 'all' ? t('All') : cat}
              </button>
            ))}
          </div>
        </div>
        {coursesQ.isError && (
          <QueryError
            error={coursesQ.error}
            onRetry={() => void coursesQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {filteredCourses.length === 0 && !coursesQ.isLoading && !coursesQ.isError ? (
          <EmptyState
            title={t('No courses created yet')}
            description={t('Add IELTS, Python / Frontend, or 1C / IFRS Accounting courses.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-canvas/60 text-left text-[11px] uppercase tracking-wider text-ink-muted">
                  <th className="py-2.5 px-4">{t('Code')}</th>
                  <th className="py-2.5 px-4">{t('Course Name')}</th>
                  <th className="py-2.5 px-4">{t('Category')}</th>
                  <th className="py-2.5 px-4">{t('Duration')}</th>
                  <th className="py-2.5 px-4 text-right">{t('Tuition Fee')}</th>
                  <th className="py-2.5 px-4">{t('Installments')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredCourses.map((c) => (
                  <tr key={c.id}>
                    <td className="py-2.5 px-4 font-mono text-xs font-semibold text-primary">
                      {c.code}
                    </td>
                    <td className="py-2.5 px-4 font-medium text-ink">{c.name}</td>
                    <td className="py-2.5 px-4">
                      <Badge tone="primary">{c.category.toUpperCase()}</Badge>
                    </td>
                    <td className="py-2.5 px-4 text-xs text-ink-muted">
                      {c.duration_weeks} {t('weeks')}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono font-medium">
                      {formatMoney(c.tuition_fee, c.currency)}
                    </td>
                    <td className="py-2.5 px-4 text-xs text-ink-muted">
                      {c.installments_count}x
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Active Cohorts / Class Groups */}
      <div>
        <h3 className="text-sm font-semibold text-ink mb-2">{t('Active Cohorts & Class Groups')}</h3>
        {cohortsQ.isError && (
          <Card className="mb-3">
            <QueryError
              error={cohortsQ.error}
              onRetry={() => void cohortsQ.refetch()}
              retryLabel={t('Retry')}
            />
          </Card>
        )}
        {cohorts.length === 0 && !cohortsQ.isLoading && !cohortsQ.isError ? (
          <Card>
            <EmptyState
              title={t('No class groups scheduled')}
              description={t('Create a cohort to assign an instructor, classroom, schedule, and students.')}
            />
          </Card>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {cohorts.map((coh) => {
              const crs = courseById.get(coh.course_id);
              const full = coh.enrolled_count >= coh.capacity;
              return (
                <Card key={coh.id} className="p-4 flex flex-col justify-between gap-3">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-primary">
                        {coh.code}
                      </span>
                      <Badge tone={full ? 'warning' : 'success'}>
                        {coh.enrolled_count} / {coh.capacity} {t('seats')}
                      </Badge>
                    </div>
                    <div className="text-sm font-semibold text-ink mt-1">{coh.name}</div>
                    {crs && <div className="text-xs text-ink-muted">{crs.name}</div>}
                    <div className="mt-2 h-1.5 w-full rounded-full bg-border overflow-hidden">
                      <div
                        className="h-full bg-primary rounded-full transition-all"
                        style={{
                          width: `${Math.min(100, Math.round((coh.enrolled_count / Math.max(1, coh.capacity)) * 100))}%`,
                        }}
                      />
                    </div>
                    <div className="mt-2 space-y-1 text-xs text-ink-muted">
                      {coh.instructor_name && (
                        <div>
                          {t('Instructor')}: <span className="text-ink">{coh.instructor_name}</span>
                        </div>
                      )}
                      {coh.room && (
                        <div>
                          {t('Room')}: <span className="text-ink">{coh.room}</span>
                        </div>
                      )}
                      {coh.schedule_text && (
                        <div>
                          {t('Schedule')}: <span className="text-ink">{coh.schedule_text}</span>
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 pt-2 border-t border-border">
                    <Button
                      variant="secondary"
                      className="flex-1"
                      onClick={() => {
                        setError('');
                        setRosterCohort(coh);
                      }}
                    >
                      <IconUsersGroup size={14} />
                      {t('Roster & Tuition')}
                    </Button>
                    <Button
                      variant="secondary"
                      className="flex-1"
                      onClick={() => {
                        setError('');
                        setSuccessMsg('');
                        setAttDraft({});
                        setAttCohort(coh);
                      }}
                    >
                      <IconCalendarCheck size={14} />
                      {t('Attendance')}
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </div>

      {/* Create Course Modal */}
      <Modal
        open={courseOpen}
        onClose={() => {
          setError('');
          setCourseOpen(false);
        }}
        title={t('New Course')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createCourse.mutate();
          }}
          className="space-y-3"
        >
          {error && <Alert>{error}</Alert>}
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Code')}>
              <Input
                value={cCode}
                onChange={(e) => setCCode(e.target.value)}
                placeholder="IELTS-INT"
                required
              />
            </Field>
            <Field label={t('Category')}>
              <Select value={cCat} onChange={(e) => setCCat(e.target.value as CourseCategory)}>
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c.toUpperCase()}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label={t('Course Name')}>
            <Input
              value={cName}
              onChange={(e) => setCName(e.target.value)}
              placeholder="IELTS Academic Intensive / Full-Stack Python"
              required
            />
          </Field>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Field label={t('Duration (weeks)')}>
              <Input
                type="number"
                min={1}
                value={cWeeks}
                onChange={(e) => setCWeeks(e.target.value)}
              />
            </Field>
            <Field label={t('Tuition Fee')}>
              <Input value={cFee} onChange={(e) => setCFee(e.target.value)} required />
            </Field>
            <Field label={t('Currency')}>
              <Input value={cCurrency} onChange={(e) => setCCurrency(e.target.value)} maxLength={3} />
            </Field>
            <Field label={t('Installments')}>
              <Input
                type="number"
                min={1}
                max={36}
                value={cInst}
                onChange={(e) => setCInst(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setError('');
                setCourseOpen(false);
              }}
            >
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={createCourse.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Create Cohort Modal */}
      <Modal
        open={cohortOpen}
        onClose={() => {
          setError('');
          setCohortOpen(false);
        }}
        title={t('New Group')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createCohort.mutate();
          }}
          className="space-y-3"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('Course')}>
            <Select value={gCourseId} onChange={(e) => setGCourseId(e.target.value)} required>
              <option value="">—</option>
              {allCourses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code} — {c.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Group Code')}>
              <Input
                value={gCode}
                onChange={(e) => setGCode(e.target.value)}
                placeholder="IELTS-G1"
                required
              />
            </Field>
            <Field label={t('Capacity')}>
              <Input
                type="number"
                min={1}
                value={gCapacity}
                onChange={(e) => setGCapacity(e.target.value)}
              />
            </Field>
          </div>
          <Field label={t('Group Name')}>
            <Input
              value={gName}
              onChange={(e) => setGName(e.target.value)}
              placeholder="Evening IELTS Band 7+ Group"
              required
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Instructor')}>
              <Input
                value={gInstructor}
                onChange={(e) => setGInstructor(e.target.value)}
                placeholder="Leyla Aliyeva"
              />
            </Field>
            <Field label={t('Room')}>
              <Input value={gRoom} onChange={(e) => setGRoom(e.target.value)} placeholder="Room 204" />
            </Field>
          </div>
          <Field label={t('Schedule')}>
            <Input
              value={gSchedule}
              onChange={(e) => setGSchedule(e.target.value)}
              placeholder="Mon / Wed / Fri 19:00-21:00"
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setError('');
                setCohortOpen(false);
              }}
            >
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={createCohort.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Roster & 1-Click Tuition Invoice Modal */}
      <Modal
        open={Boolean(rosterCohort)}
        onClose={() => {
          setError('');
          setRosterCohort(null);
        }}
        title={rosterCohort ? `${rosterCohort.code} — ${t('Roster & Tuition')}` : ''}
        size="lg"
      >
        {rosterCohort && (
          <div className="space-y-4">
            {error && <Alert>{error}</Alert>}
            {canWrite && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setError('');
                  enrollStudent.mutate();
                }}
                className="flex flex-wrap items-end gap-2 rounded-lg border border-border bg-canvas/40 p-3"
              >
                <div className="flex-1 min-w-[200px]">
                  <Field label={t('Student')}>
                    <Select
                      value={enrollStudentId}
                      onChange={(e) => setEnrollStudentId(e.target.value)}
                      required
                    >
                      <option value="">—</option>
                      {(studentsQ.data ?? []).map((s) => (
                        <option key={s.id} value={s.id}>
                          {studentLabel(s.id)}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                <Field label={t('Agreed Fee (optional)')}>
                  <Input
                    className="w-32"
                    value={enrollFee}
                    onChange={(e) => setEnrollFee(e.target.value)}
                    placeholder={t('Course default')}
                  />
                </Field>
                <Button type="submit" variant="primary" disabled={enrollStudent.isPending}>
                  <IconPlus size={14} />
                  {t('Enroll')}
                </Button>
              </form>
            )}

            {(enrollmentsQ.data ?? []).length === 0 ? (
              <p className="text-xs text-ink-muted text-center py-6">
                {t('No students enrolled in this group yet.')}
              </p>
            ) : (
              <div className="divide-y divide-border border border-border rounded-lg">
                {(enrollmentsQ.data ?? []).map((enr) => {
                  const crs = courseById.get(rosterCohort.course_id);
                  const instCount = crs?.installments_count ?? 1;
                  const chosenInst = invoiceInstallment[enr.id] ?? 'full';
                  return (
                    <div
                      key={enr.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-xs"
                    >
                      <div>
                        <div className="font-medium text-ink">{studentLabel(enr.student_id)}</div>
                        <div className="text-ink-muted tabular-nums">
                          {t('Enrolled')}: {enr.enrolled_date} ·{' '}
                          {formatMoney(enr.agreed_fee, enr.currency)}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        {enr.invoice_id ? (
                          <Badge tone="success">{t('Invoiced')}</Badge>
                        ) : canInvoice ? (
                          <>
                            {instCount > 1 && (
                              <Select
                                className="w-36 h-8 text-xs"
                                value={chosenInst}
                                onChange={(e) =>
                                  setInvoiceInstallment((prev) => ({
                                    ...prev,
                                    [enr.id]: e.target.value,
                                  }))
                                }
                              >
                                <option value="full">{t('Full Tuition')}</option>
                                {Array.from({ length: instCount }, (_, i) => i + 1).map((n) => (
                                  <option key={n} value={String(n)}>
                                    {t('Installment')} {n}/{instCount}
                                  </option>
                                ))}
                              </Select>
                            )}
                            <Button
                              size="sm"
                              variant="primary"
                              onClick={() =>
                                createTuitionInvoice.mutate({
                                  enrollmentId: enr.id,
                                  installmentNumber:
                                    chosenInst === 'full' ? null : Number(chosenInst),
                                })
                              }
                              disabled={createTuitionInvoice.isPending}
                            >
                              <IconFileInvoice size={14} />
                              {t('Create Invoice')}
                            </Button>
                          </>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Bulk Class Attendance Modal */}
      <Modal
        open={Boolean(attCohort)}
        onClose={() => {
          setError('');
          setAttCohort(null);
        }}
        title={attCohort ? `${attCohort.code} — ${t('Class Attendance')}` : ''}
        size="lg"
      >
        {attCohort && (
          <div className="space-y-4">
            {error && <Alert>{error}</Alert>}
            <div className="flex items-center gap-3">
              <Field label={t('Session Date')}>
                <Input
                  type="date"
                  className="w-44"
                  value={sessionDate}
                  onChange={(e) => {
                    setSessionDate(e.target.value);
                    setAttDraft({});
                  }}
                />
              </Field>
            </div>

            {(enrollmentsQ.data ?? []).length === 0 ? (
              <p className="text-xs text-ink-muted text-center py-6">
                {t('Enroll students in this group first before taking attendance.')}
              </p>
            ) : (
              <div className="divide-y divide-border border border-border rounded-lg">
                {(enrollmentsQ.data ?? []).map((enr) => {
                  const existing = (attendanceQ.data ?? []).find(
                    (a) => a.student_id === enr.student_id,
                  );
                  const currentStatus =
                    attDraft[enr.student_id] ??
                    (existing?.status as AttendanceStatus | undefined) ??
                    'present';
                  return (
                    <div
                      key={enr.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                    >
                      <span className="font-medium text-ink">{studentLabel(enr.student_id)}</span>
                      <div className="flex gap-1">
                        {(['present', 'late', 'absent', 'excused'] as const).map((st) => (
                          <button
                            key={st}
                            type="button"
                            onClick={() =>
                              setAttDraft((prev) => ({ ...prev, [enr.student_id]: st }))
                            }
                            className={`px-2.5 py-1 rounded text-[11px] font-medium capitalize ${
                              currentStatus === st
                                ? st === 'present'
                                  ? 'bg-emerald-600 text-white'
                                  : st === 'late'
                                    ? 'bg-amber-500 text-white'
                                    : st === 'absent'
                                      ? 'bg-rose-600 text-white'
                                      : 'bg-sky-600 text-white'
                                : 'bg-canvas text-ink-muted hover:text-ink'
                            }`}
                          >
                            {st}
                          </button>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            <div className="flex justify-end gap-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setError('');
                  setAttCohort(null);
                }}
              >
                {t('Cancel')}
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  setError('');
                  saveAttendance.mutate();
                }}
                disabled={saveAttendance.isPending || (enrollmentsQ.data ?? []).length === 0}
              >
                {t('Save Attendance')}
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
