import {
  IconFileCertificate,
  IconFolderCheck,
  IconPencil,
  IconWorld,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, extractErrorMessage } from '../../../api/client';
import type { components } from '../../../api/schema';
import { DocumentChatter } from '../../../components/DocumentChatter';
import { StatusBar } from '../../../components/StatusBar';
import { Alert, Button, Field, Input, Modal, QueryError, Select } from '../../../components/ui';
import { useT } from '../../../i18n';
import { StudentAcademicsTab } from './StudentAcademicsTab';
import { StudentDocumentVaultTab } from './StudentDocumentVaultTab';
import { StudentScoresTab } from './StudentScoresTab';
import { ALL_STAGES, PIPELINE_STAGES } from './types';
import type { PartyOut, StudentOut, StudentStage } from './types';

export function StudentDossierModal({
  studentId,
  initialStudent,
  partyById,
  permissions,
  canWrite,
  onClose,
}: {
  studentId: string | null;
  initialStudent: StudentOut | null;
  partyById: Map<string, PartyOut>;
  permissions: string[];
  canWrite: boolean;
  onClose: () => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canReadCourses = permissions.includes('education.course.read');
  const canReadAbroad = permissions.includes('education.abroad.read');

  const [sheetTab, setSheetTab] = useState<'vault' | 'scores' | 'academics' | 'chatter'>('vault');
  const [error, setError] = useState('');
  const [editProfile, setEditProfile] = useState(false);
  const [eSchool, setESchool] = useState('');
  const [eGpa, setEGpa] = useState('');
  const [eIntake, setEIntake] = useState('');
  const [eSubject, setESubject] = useState('');
  const [eAdvisor, setEAdvisor] = useState('');
  const [eNotes, setENotes] = useState('');

  const detailQ = useQuery({
    queryKey: ['education', 'student', studentId],
    enabled: Boolean(studentId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/students/{student_id}', {
        params: { path: { student_id: studentId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const studentAttachmentsQ = useQuery({
    queryKey: ['attachments', 'student', studentId],
    enabled: Boolean(studentId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/attachments', {
        params: { query: { resource_type: 'student', resource_id: studentId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const studentEnrollmentsQ = useQuery({
    queryKey: ['education', 'student-enrollments', studentId],
    enabled: Boolean(studentId && canReadCourses),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/enrollments', {
        params: { query: { student_id: studentId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const cohortsQ = useQuery({
    queryKey: ['education', 'cohorts', 'lookup'],
    enabled: Boolean(studentId && canReadCourses),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/cohorts');
      if (err) throw err;
      return data;
    },
  });

  const studentAppsQ = useQuery({
    queryKey: ['education', 'student-apps', studentId],
    enabled: Boolean(studentId && canReadAbroad),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/applications', {
        params: { query: { student_id: studentId!, limit: 50 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const progsQ = useQuery({
    queryKey: ['education', 'programs', 'lookup'],
    enabled: Boolean(studentId && canReadAbroad),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/programs');
      if (err) throw err;
      return data;
    },
  });

  const unisQ = useQuery({
    queryKey: ['education', 'universities', 'lookup'],
    enabled: Boolean(studentId && canReadAbroad),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/universities');
      if (err) throw err;
      return data;
    },
  });

  const updateStudentMut = useMutation({
    mutationFn: async ({
      student,
      body,
    }: {
      student: StudentOut;
      body: Omit<components['schemas']['StudentUpdate'], 'version'>;
    }) => {
      const { data, error: err } = await api.PATCH('/api/v1/education/students/{student_id}', {
        params: { path: { student_id: student.id } },
        body: { version: student.version, ...body },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setError('');
      setEditProfile(false);
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['education', 'student', studentId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const activeStudent = detailQ.data ?? initialStudent;
  const activeDocs = activeStudent?.documents ?? [];
  const activeScores = activeStudent?.scores ?? [];
  const verifiedCount = activeDocs.filter((d) => d.verified).length;
  const uploadedCount = activeDocs.filter((d) => Boolean(d.attachment_id)).length;
  const readinessPct =
    activeDocs.length > 0 ? Math.round((verifiedCount / activeDocs.length) * 100) : 0;

  function startEditProfile(st: StudentOut) {
    setESchool(st.current_school ?? '');
    setEGpa(st.gpa ? Number(st.gpa).toString() : '');
    setEIntake(st.target_intake ?? '');
    setESubject(st.preferred_subject ?? '');
    setEAdvisor(st.advisor_name ?? '');
    setENotes(st.notes ?? '');
    setEditProfile(true);
  }

  function handleClose() {
    setError('');
    setEditProfile(false);
    onClose();
  }

  return (
    <Modal
      open={Boolean(studentId && activeStudent)}
      onClose={handleClose}
      title={
        activeStudent
          ? `${activeStudent.reference} — ${partyById.get(activeStudent.party_id)?.name ?? t('Student')}`
          : ''
      }
      size="xl"
    >
      {activeStudent && (
        <div className="space-y-4">
          {error && <Alert>{error}</Alert>}
          {detailQ.isError && (
            <QueryError
              error={detailQ.error}
              onRetry={() => void detailQ.refetch()}
              retryLabel={t('Retry')}
            />
          )}

          {/* Lifecycle StatusBar + Stage Switcher */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <StatusBar
              steps={PIPELINE_STAGES.map((s) => ({ id: s, label: s }))}
              current={activeStudent.stage}
              dangerStates={['withdrawn']}
            />
            {canWrite && (
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() =>
                    editProfile ? setEditProfile(false) : startEditProfile(activeStudent)
                  }
                >
                  <IconPencil size={13} />
                  {editProfile ? t('Cancel') : t('Edit')}
                </Button>
                <Select
                  className="w-36 h-8 text-xs"
                  value={activeStudent.stage}
                  onChange={(e) => {
                    setError('');
                    updateStudentMut.mutate({
                      student: activeStudent,
                      body: { stage: e.target.value as StudentStage },
                    });
                  }}
                >
                  {ALL_STAGES.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </Select>
              </div>
            )}
          </div>

          {/* 4 Live Student Base KPI Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="rounded-lg border border-border bg-surface-subtle/60 p-3">
              <div className="text-[11px] uppercase tracking-wider text-ink-muted">
                {t('Document Readiness')}
              </div>
              <div className="mt-1 flex items-baseline justify-between">
                <span className="text-lg font-bold text-primary tabular-nums">{readinessPct}%</span>
                <span className="text-[11px] text-ink-muted tabular-nums">
                  {uploadedCount} {t('files')} · {verifiedCount}/{activeDocs.length}
                </span>
              </div>
              <div className="mt-1.5 h-1.5 w-full rounded-full bg-border overflow-hidden">
                <div
                  className="h-full bg-primary rounded-full transition-all"
                  style={{ width: `${readinessPct}%` }}
                />
              </div>
            </div>
            <div className="rounded-lg border border-border bg-surface-subtle/60 p-3">
              <div className="text-[11px] uppercase tracking-wider text-ink-muted">
                {t('Exam Scores')}
              </div>
              <div className="mt-1 text-lg font-bold text-ink tabular-nums">
                {activeScores.length}
              </div>
              <div className="text-[11px] text-ink-muted truncate">
                {activeScores
                  .slice(0, 2)
                  .map((s) => `${s.exam_type.toUpperCase()} ${Number(s.score)}`)
                  .join(' · ') || '—'}
              </div>
            </div>
            <div className="rounded-lg border border-border bg-surface-subtle/60 p-3">
              <div className="text-[11px] uppercase tracking-wider text-ink-muted">
                {t('Courses & Groups')}
              </div>
              <div className="mt-1 text-lg font-bold text-ink tabular-nums">
                {(studentEnrollmentsQ.data ?? []).length}
              </div>
              <div className="text-[11px] text-ink-muted truncate">{t('Active enrollments')}</div>
            </div>
            <div className="rounded-lg border border-border bg-surface-subtle/60 p-3">
              <div className="text-[11px] uppercase tracking-wider text-ink-muted">
                {t('Applications')}
              </div>
              <div className="mt-1 text-lg font-bold text-ink tabular-nums">
                {(studentAppsQ.data ?? []).length}
              </div>
              <div className="text-[11px] text-ink-muted truncate">
                {activeStudent.target_intake || t('Study abroad')}
              </div>
            </div>
          </div>

          {/* Profile Summary or Inline Profile Editor */}
          {editProfile ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setError('');
                updateStudentMut.mutate({
                  student: activeStudent,
                  body: {
                    current_school: eSchool.trim() || null,
                    gpa: eGpa.trim() || null,
                    target_intake: eIntake.trim() || null,
                    preferred_subject: eSubject.trim() || null,
                    advisor_name: eAdvisor.trim() || null,
                    notes: eNotes.trim() || null,
                  },
                });
              }}
              className="rounded-lg border border-primary/30 bg-primary-soft/30 p-3 space-y-3"
            >
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                <Field label={t('Current School')}>
                  <Input value={eSchool} onChange={(e) => setESchool(e.target.value)} />
                </Field>
                <Field label="GPA">
                  <Input value={eGpa} onChange={(e) => setEGpa(e.target.value)} />
                </Field>
                <Field label={t('Target Intake')}>
                  <Input value={eIntake} onChange={(e) => setEIntake(e.target.value)} />
                </Field>
                <Field label={t('Preferred Subject')}>
                  <Input value={eSubject} onChange={(e) => setESubject(e.target.value)} />
                </Field>
                <Field label={t('Advisor')}>
                  <Input value={eAdvisor} onChange={(e) => setEAdvisor(e.target.value)} />
                </Field>
              </div>
              <Field label={t('Notes')}>
                <Input
                  value={eNotes}
                  onChange={(e) => setENotes(e.target.value)}
                  placeholder="Scholarship goals, parent contact, visa history…"
                />
              </Field>
              <div className="flex justify-end gap-2">
                <Button size="sm" variant="secondary" onClick={() => setEditProfile(false)}>
                  {t('Cancel')}
                </Button>
                <Button
                  size="sm"
                  type="submit"
                  variant="primary"
                  disabled={updateStudentMut.isPending}
                >
                  {t('Save')}
                </Button>
              </div>
            </form>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 rounded-lg border border-border bg-surface-subtle/40 p-3 text-xs">
              <div>
                <div className="text-ink-muted">{t('Current School')}</div>
                <div className="font-medium text-ink">{activeStudent.current_school || '—'}</div>
              </div>
              <div>
                <div className="text-ink-muted">GPA</div>
                <div className="font-medium text-ink tabular-nums">
                  {activeStudent.gpa
                    ? `${Number(activeStudent.gpa).toFixed(2)} / ${activeStudent.gpa_scale || '100'}`
                    : '—'}
                </div>
              </div>
              <div>
                <div className="text-ink-muted">{t('Target Intake')}</div>
                <div className="font-medium text-ink">{activeStudent.target_intake || '—'}</div>
              </div>
              <div>
                <div className="text-ink-muted">{t('Preferred Subject')}</div>
                <div className="font-medium text-ink">{activeStudent.preferred_subject || '—'}</div>
              </div>
              <div>
                <div className="text-ink-muted">{t('Advisor')}</div>
                <div className="font-medium text-ink">{activeStudent.advisor_name || '—'}</div>
              </div>
            </div>
          )}

          {/* Inner Tabs */}
          <div className="flex flex-wrap gap-2 border-b border-border pb-2">
            <button
              type="button"
              onClick={() => setSheetTab('vault')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer transition-colors ${
                sheetTab === 'vault'
                  ? 'bg-primary text-white'
                  : 'bg-surface-subtle text-ink-muted hover:text-ink'
              }`}
            >
              <IconFolderCheck size={14} />
              {t('Document Vault')} ({activeDocs.length})
            </button>
            <button
              type="button"
              onClick={() => setSheetTab('scores')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer transition-colors ${
                sheetTab === 'scores'
                  ? 'bg-primary text-white'
                  : 'bg-surface-subtle text-ink-muted hover:text-ink'
              }`}
            >
              <IconFileCertificate size={14} />
              {t('Exam Scores')} ({activeScores.length})
            </button>
            <button
              type="button"
              onClick={() => setSheetTab('academics')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer transition-colors ${
                sheetTab === 'academics'
                  ? 'bg-primary text-white'
                  : 'bg-surface-subtle text-ink-muted hover:text-ink'
              }`}
            >
              <IconWorld size={14} />
              {t('Courses & Applications')}
            </button>
            <button
              type="button"
              onClick={() => setSheetTab('chatter')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer transition-colors ${
                sheetTab === 'chatter'
                  ? 'bg-primary text-white'
                  : 'bg-surface-subtle text-ink-muted hover:text-ink'
              }`}
            >
              {t('Attachments & Audit History')}
            </button>
          </div>

          {sheetTab === 'vault' && (
            <>
              {studentAttachmentsQ.isError && (
                <QueryError
                  error={studentAttachmentsQ.error}
                  onRetry={() => void studentAttachmentsQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}
              <StudentDocumentVaultTab
                student={activeStudent}
                attachments={studentAttachmentsQ.data ?? []}
                canWrite={canWrite}
                onError={setError}
              />
            </>
          )}

          {sheetTab === 'scores' && (
            <StudentScoresTab student={activeStudent} canWrite={canWrite} onError={setError} />
          )}

          {sheetTab === 'academics' && (
            <>
              {studentEnrollmentsQ.isError && (
                <QueryError
                  error={studentEnrollmentsQ.error}
                  onRetry={() => void studentEnrollmentsQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}
              {studentAppsQ.isError && (
                <QueryError
                  error={studentAppsQ.error}
                  onRetry={() => void studentAppsQ.refetch()}
                  retryLabel={t('Retry')}
                />
              )}
              <StudentAcademicsTab
                enrollments={studentEnrollmentsQ.data ?? []}
                cohorts={cohortsQ.data ?? []}
                applications={studentAppsQ.data ?? []}
                programs={progsQ.data ?? []}
                universities={unisQ.data ?? []}
              />
            </>
          )}

          {sheetTab === 'chatter' && (
            <DocumentChatter
              resourceType="student"
              resourceId={activeStudent.id}
              permissions={permissions}
              canWrite={canWrite}
            />
          )}
        </div>
      )}
    </Modal>
  );
}
