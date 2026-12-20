import {
  IconBook,
  IconCheck,
  IconDownload,
  IconFileCertificate,
  IconFileCheck,
  IconFolderCheck,
  IconPencil,
  IconPlus,
  IconSearch,
  IconSparkles,
  IconTrash,
  IconUpload,
  IconWorld,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { ChangeEvent, DragEvent, FormEvent } from 'react';
import { api, extractErrorMessage, postMultipart } from '../../api/client';
import type { components } from '../../api/schema';
import { DocumentChatter } from '../../components/DocumentChatter';
import { StatusBar } from '../../components/StatusBar';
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
  Pagination,
  Select,
} from '../../components/ui';
import { useT } from '../../i18n';

type StudentOut = components['schemas']['StudentOut'];
type AttachmentOut = components['schemas']['AttachmentOut'];
type StudentStage = components['schemas']['StudentCreate']['stage'];
type ExamType = components['schemas']['StudentScoreCreate']['exam_type'];
type DocumentType = components['schemas']['StudentDocumentCreate']['document_type'];

const STAGES: readonly StudentStage[] = [
  'lead',
  'counselling',
  'active',
  'applied',
  'admitted',
  'visa',
  'enrolled',
  'graduated',
];

const EXAM_TYPES: readonly ExamType[] = [
  'ielts',
  'toefl',
  'sat',
  'yks_tyt',
  'yks_say',
  'yks_ea',
  'til_i',
  'gpa_100',
  'dim',
  'english_cefr',
  'mock_ielts',
  'other',
];

const DOC_TYPES: readonly DocumentType[] = [
  'passport',
  'transcript',
  'diploma',
  'exam',
  'language',
  'cv',
  'motivation',
  'recommendation',
  'financial',
  'visa',
  'contract',
  'other',
];

const PAGE_SIZE = 20;

function isExpiringSoon(expiry: string | null | undefined): 'expired' | 'soon' | null {
  if (!expiry) return null;
  const diffDays = (new Date(expiry).getTime() - Date.now()) / (1000 * 60 * 60 * 24);
  if (diffDays < 0) return 'expired';
  if (diffDays <= 60) return 'soon';
  return null;
}

export function StudentsPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('education.student.write');
  const canCreateParty = permissions.includes('core.party.write');
  const canReadCourses = permissions.includes('education.course.read');
  const canReadAbroad = permissions.includes('education.abroad.read');

  const [stageFilter, setStageFilter] = useState<'all' | StudentStage>('all');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState('');

  const [createOpen, setCreateOpen] = useState(false);
  const [contactMode, setContactMode] = useState<'existing' | 'new'>('new');
  const [partyId, setPartyId] = useState('');
  const [newName, setNewName] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [newPhone, setNewPhone] = useState('');
  const [stage, setStage] = useState<StudentStage>('lead');
  const [school, setSchool] = useState('');
  const [gpa, setGpa] = useState('');
  const [gpaScale, setGpaScale] = useState('100');
  const [targetIntake, setTargetIntake] = useState('Fall 2027');
  const [preferredSubject, setPreferredSubject] = useState('');
  const [advisorName, setAdvisorName] = useState('');

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [sheetTab, setSheetTab] = useState<'vault' | 'scores' | 'academics' | 'chatter'>('vault');
  const [dragDocId, setDragDocId] = useState<string | null>(null);
  const [uploadingDocId, setUploadingDocId] = useState<string | null>(null);

  // Inline profile edit state
  const [editProfile, setEditProfile] = useState(false);
  const [eSchool, setESchool] = useState('');
  const [eGpa, setEGpa] = useState('');
  const [eIntake, setEIntake] = useState('');
  const [eSubject, setESubject] = useState('');
  const [eAdvisor, setEAdvisor] = useState('');
  const [eNotes, setENotes] = useState('');

  // Add score state
  const [examType, setExamType] = useState<ExamType>('ielts');
  const [scoreVal, setScoreVal] = useState('');
  const [maxScore, setMaxScore] = useState('');
  const [secR, setSecR] = useState('');
  const [secL, setSecL] = useState('');
  const [secW, setSecW] = useState('');
  const [secS, setSecS] = useState('');
  const [secM, setSecM] = useState('');
  const [validUntil, setValidUntil] = useState('');

  // Add document state
  const [docType, setDocType] = useState<DocumentType>('passport');
  const [docTitle, setDocTitle] = useState('');
  const [docExpiry, setDocExpiry] = useState('');

  const studentsQ = useQuery({
    queryKey: ['education', 'students', stageFilter, search, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/students', {
        params: {
          query: {
            stage: stageFilter === 'all' ? undefined : stageFilter,
            search: search.trim() || undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const partiesQ = useQuery({
    queryKey: ['parties', 'lookup'],
    enabled: permissions.includes('core.party.read'),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/parties', {
        params: { query: { limit: 100 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const detailQ = useQuery({
    queryKey: ['education', 'student', selectedId],
    enabled: Boolean(selectedId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/students/{student_id}', {
        params: { path: { student_id: selectedId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const studentAttachmentsQ = useQuery({
    queryKey: ['attachments', 'student', selectedId],
    enabled: Boolean(selectedId),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/attachments', {
        params: { query: { resource_type: 'student', resource_id: selectedId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const studentEnrollmentsQ = useQuery({
    queryKey: ['education', 'student-enrollments', selectedId],
    enabled: Boolean(selectedId && canReadCourses),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/enrollments', {
        params: { query: { student_id: selectedId! } },
      });
      if (err) throw err;
      return data;
    },
  });

  const cohortsQ = useQuery({
    queryKey: ['education', 'cohorts', 'lookup'],
    enabled: Boolean(selectedId && canReadCourses),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/cohorts');
      if (err) throw err;
      return data;
    },
  });

  const studentAppsQ = useQuery({
    queryKey: ['education', 'student-apps', selectedId],
    enabled: Boolean(selectedId && canReadAbroad),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/applications', {
        params: { query: { student_id: selectedId!, limit: 50 } },
      });
      if (err) throw err;
      return data.items;
    },
  });

  const progsQ = useQuery({
    queryKey: ['education', 'programs', 'lookup'],
    enabled: Boolean(selectedId && canReadAbroad),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/programs');
      if (err) throw err;
      return data;
    },
  });

  const unisQ = useQuery({
    queryKey: ['education', 'universities', 'lookup'],
    enabled: Boolean(selectedId && canReadAbroad),
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/universities');
      if (err) throw err;
      return data;
    },
  });

  const createStudent = useMutation({
    mutationFn: async () => {
      if (!activeCompanyId) throw new Error('Select a company first.');
      let resolvedPartyId = partyId;
      if (contactMode === 'new') {
        if (!newName.trim()) throw new Error('Student full name is required.');
        const { data: createdParty, error: pErr } = await api.POST('/api/v1/parties', {
          body: {
            name: newName.trim(),
            party_type: 'person',
            is_customer: true,
            is_vendor: false,
            email: newEmail.trim() || null,
            phone: newPhone.trim() || null,
          },
        });
        if (pErr) throw pErr;
        resolvedPartyId = createdParty.id;
      }
      if (!resolvedPartyId) throw new Error('Select a contact.');
      const { data, error: err } = await api.POST('/api/v1/education/students', {
        body: {
          company_id: activeCompanyId,
          party_id: resolvedPartyId,
          stage,
          nationality: 'AZ',
          current_school: school.trim() || null,
          gpa: gpa.trim() || null,
          gpa_scale: gpaScale.trim() || null,
          target_intake: targetIntake.trim() || null,
          preferred_subject: preferredSubject.trim() || null,
          advisor_name: advisorName.trim() || null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['parties'] });
      setCreateOpen(false);
      setSelectedId(created.id);
      setSheetTab('vault');
    },
    onError: (err) => setError(extractErrorMessage(err)),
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
      setEditProfile(false);
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const addScore = useMutation({
    mutationFn: async () => {
      if (!selectedId) throw new Error('No student selected.');
      const { data, error: err } = await api.POST('/api/v1/education/students/{student_id}/scores', {
        params: { path: { student_id: selectedId } },
        body: {
          exam_type: examType,
          score: scoreVal.trim(),
          max_score: maxScore.trim() || null,
          reading: secR.trim() || null,
          listening: secL.trim() || null,
          writing: secW.trim() || null,
          speaking: secS.trim() || null,
          math: secM.trim() || null,
          valid_until: validUntil || null,
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setScoreVal('');
      setSecR('');
      setSecL('');
      setSecW('');
      setSecS('');
      setSecM('');
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const deleteScore = useMutation({
    mutationFn: async (scoreId: string) => {
      const { error: err } = await api.DELETE(
        '/api/v1/education/students/{student_id}/scores/{score_id}',
        { params: { path: { student_id: selectedId!, score_id: scoreId } } },
      );
      if (err) throw err;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const addDoc = useMutation({
    mutationFn: async () => {
      if (!selectedId) throw new Error('No student selected.');
      const { data, error: err } = await api.POST(
        '/api/v1/education/students/{student_id}/documents',
        {
          params: { path: { student_id: selectedId } },
          body: {
            document_type: docType,
            title: docTitle.trim(),
            expiry_date: docExpiry || null,
          },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      setDocTitle('');
      setDocExpiry('');
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const populateChecklist = useMutation({
    mutationFn: async () => {
      if (!selectedId) throw new Error('No student selected.');
      const { data, error: err } = await api.POST(
        '/api/v1/education/students/{student_id}/documents/populate-checklist',
        { params: { path: { student_id: selectedId } } },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const verifyDoc = useMutation({
    mutationFn: async ({ docId, verified }: { docId: string; verified: boolean }) => {
      const { data, error: err } = await api.PATCH(
        '/api/v1/education/students/{student_id}/documents/{doc_id}/verify',
        {
          params: { path: { student_id: selectedId!, doc_id: docId } },
          body: { verified },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const deleteDoc = useMutation({
    mutationFn: async (docId: string) => {
      const { error: err } = await api.DELETE(
        '/api/v1/education/students/{student_id}/documents/{doc_id}',
        { params: { path: { student_id: selectedId!, doc_id: docId } } },
      );
      if (err) throw err;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'students'] });
      qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  async function uploadAndLinkFile(docId: string, file: File) {
    if (!selectedId) return;
    setError('');
    setUploadingDocId(docId);
    try {
      const fd = new FormData();
      fd.append('resource_type', 'student');
      fd.append('resource_id', selectedId);
      fd.append('file', file);
      const uploaded = await postMultipart<AttachmentOut>('/api/v1/attachments', fd);
      const { error: linkErr } = await api.PATCH(
        '/api/v1/education/students/{student_id}/documents/{doc_id}/attach',
        {
          params: { path: { student_id: selectedId, doc_id: docId } },
          body: { attachment_id: uploaded.id },
        },
      );
      if (linkErr) throw linkErr;
      await qc.invalidateQueries({ queryKey: ['education', 'student', selectedId] });
      await qc.invalidateQueries({ queryKey: ['education', 'students'] });
      await qc.invalidateQueries({ queryKey: ['attachments', 'student', selectedId] });
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setUploadingDocId(null);
    }
  }

  function handleDocFileDrop(e: DragEvent<HTMLDivElement>, docId: string) {
    if (!canWrite) return;
    e.preventDefault();
    setDragDocId(null);
    const file = e.dataTransfer.files?.[0];
    if (file) void uploadAndLinkFile(docId, file);
  }

  function handleDocFileInput(e: ChangeEvent<HTMLInputElement>, docId: string) {
    const file = e.target.files?.[0];
    if (file) void uploadAndLinkFile(docId, file);
    e.target.value = '';
  }

  const partyById = new Map((partiesQ.data ?? []).map((p) => [p.id, p]));
  const attachmentById = new Map((studentAttachmentsQ.data ?? []).map((a) => [a.id, a]));
  const cohortById = new Map((cohortsQ.data ?? []).map((c) => [c.id, c]));
  const progById = new Map((progsQ.data ?? []).map((p) => [p.id, p]));
  const uniById = new Map((unisQ.data ?? []).map((u) => [u.id, u]));

  const items = studentsQ.data?.items ?? [];
  const total = studentsQ.data?.total ?? 0;
  const activeStudent = detailQ.data ?? items.find((s) => s.id === selectedId) ?? null;

  function openStudentBase(st: StudentOut) {
    setError('');
    setEditProfile(false);
    setSelectedId(st.id);
    setSheetTab('vault');
  }

  function startEditProfile(st: StudentOut) {
    setESchool(st.current_school ?? '');
    setEGpa(st.gpa ? Number(st.gpa).toString() : '');
    setEIntake(st.target_intake ?? '');
    setESubject(st.preferred_subject ?? '');
    setEAdvisor(st.advisor_name ?? '');
    setENotes(st.notes ?? '');
    setEditProfile(true);
  }

  function openCreate() {
    setError('');
    setContactMode(canCreateParty ? 'new' : 'existing');
    setPartyId(partiesQ.data?.[0]?.id ?? '');
    setNewName('');
    setNewEmail('');
    setNewPhone('');
    setStage('lead');
    setSchool('');
    setGpa('');
    setPreferredSubject('');
    setAdvisorName('');
    setCreateOpen(true);
  }

  function submitCreate(e: FormEvent) {
    e.preventDefault();
    setError('');
    createStudent.mutate();
  }

  const activeDocs = activeStudent?.documents ?? [];
  const activeScores = activeStudent?.scores ?? [];
  const verifiedCount = activeDocs.filter((d) => d.verified).length;
  const uploadedCount = activeDocs.filter((d) => Boolean(d.attachment_id)).length;
  const readinessPct = activeDocs.length > 0 ? Math.round((verifiedCount / activeDocs.length) * 100) : 0;

  return (
    <div>
      <PageHeader
        pretitle={t('Education')}
        title={t('Students')}
        actions={
          <div className="flex items-center gap-2">
            <a
              href="/api/v1/exports/education.xlsx"
              className="inline-flex items-center gap-1.5 h-9 px-3 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle transition-colors"
            >
              <IconDownload size={14} />
              {t('Export Excel')}
            </a>
            {canWrite && (
              <Button variant="primary" onClick={openCreate}>
                <IconPlus size={15} />
                {t('New Student')}
              </Button>
            )}
          </div>
        }
      />

      {error && (
        <div className="mb-3">
          <Alert>{error}</Alert>
        </div>
      )}

      <Card>
        <div className="flex flex-wrap items-center gap-2 px-4 py-3 border-b border-border">
          <div className="relative flex-1 min-w-[200px] max-w-xs">
            <IconSearch
              size={14}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-muted"
            />
            <Input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
              placeholder={t('Search student name, STU ref, school…')}
              className="pl-8"
            />
          </div>
          <div className="flex flex-wrap gap-1">
            {(['all', ...STAGES] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => {
                  setStageFilter(st);
                  setOffset(0);
                }}
                className={`px-2.5 py-1 rounded-md text-xs font-medium capitalize transition-colors cursor-pointer ${
                  stageFilter === st
                    ? 'bg-primary text-white shadow-2xs'
                    : 'bg-surface-subtle text-ink-muted hover:text-ink'
                }`}
              >
                {st === 'all' ? t('All') : st}
              </button>
            ))}
          </div>
        </div>

        {items.length === 0 ? (
          <EmptyState
            title={t('No students yet')}
            description={t('Register your first academy learner or study-abroad applicant.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-surface-subtle/60 text-left text-[11px] uppercase tracking-wider text-ink-muted">
                  <th className="py-2.5 px-3">{t('Reference')}</th>
                  <th className="py-2.5 px-3">{t('Student')}</th>
                  <th className="py-2.5 px-3">{t('Stage')}</th>
                  <th className="py-2.5 px-3">{t('School & GPA')}</th>
                  <th className="py-2.5 px-3">{t('Intake & Subject')}</th>
                  <th className="py-2.5 px-3">{t('Scores')}</th>
                  <th className="py-2.5 px-3">{t('Document Vault')}</th>
                  <th className="py-2.5 px-3 text-right">{t('Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((st) => {
                  const party = partyById.get(st.party_id);
                  const docs = st.documents ?? [];
                  const scores = st.scores ?? [];
                  const verifiedDocs = docs.filter((d) => d.verified).length;
                  const pct = docs.length > 0 ? Math.round((verifiedDocs / docs.length) * 100) : 0;
                  return (
                    <tr
                      key={st.id}
                      onClick={() => openStudentBase(st)}
                      className="hover:bg-surface-subtle/50 cursor-pointer transition-colors"
                    >
                      <td className="py-2.5 px-3 font-mono text-xs font-semibold text-primary whitespace-nowrap">
                        {st.reference}
                      </td>
                      <td className="py-2.5 px-3 max-w-[200px]">
                        <div className="font-medium text-ink truncate">
                          {party?.name ?? st.party_id.slice(0, 8)}
                        </div>
                        {(party?.phone || party?.email) && (
                          <div className="text-xs text-ink-muted truncate">
                            {party.phone || party.email}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <Badge
                          tone={
                            st.stage === 'enrolled' || st.stage === 'graduated'
                              ? 'success'
                              : st.stage === 'admitted' || st.stage === 'visa'
                                ? 'primary'
                                : st.stage === 'withdrawn'
                                  ? 'danger'
                                  : 'neutral'
                          }
                        >
                          {st.stage}
                        </Badge>
                      </td>
                      <td className="py-2.5 px-3 text-xs text-ink max-w-[160px]">
                        <div className="truncate">{st.current_school || '—'}</div>
                        {st.gpa && (
                          <div className="text-ink-muted tabular-nums">
                            GPA {Number(st.gpa).toFixed(1)}
                            {st.gpa_scale ? `/${st.gpa_scale}` : ''}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-xs text-ink max-w-[150px]">
                        <div className="truncate">{st.target_intake || '—'}</div>
                        <div className="text-ink-muted truncate">{st.preferred_subject || ''}</div>
                      </td>
                      <td className="py-2.5 px-3 text-xs whitespace-nowrap">
                        <Badge tone={scores.length > 0 ? 'primary' : 'neutral'}>
                          {scores.length} {t('scores')}
                        </Badge>
                      </td>
                      <td className="py-2.5 px-3 text-xs whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <div className="w-14 h-1.5 rounded-full bg-border overflow-hidden">
                            <div
                              className="h-full bg-primary rounded-full transition-all"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <span className="text-ink-muted tabular-nums">
                            {verifiedDocs}/{docs.length}
                          </span>
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={(e) => {
                            e.stopPropagation();
                            openStudentBase(st);
                          }}
                        >
                          {t('Open Base')}
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <Pagination
          total={total}
          limit={PAGE_SIZE}
          offset={offset}
          onChange={setOffset}
          prevLabel={t('Previous')}
          nextLabel={t('Next')}
        />
      </Card>

      {/* Create Student Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title={t('New Student')}
        size="lg"
      >
        <form onSubmit={submitCreate} className="space-y-3">
          {canCreateParty && (
            <div className="flex gap-2 border-b border-border pb-2">
              <button
                type="button"
                onClick={() => setContactMode('new')}
                className={`px-3 py-1 rounded-md text-xs font-medium cursor-pointer ${
                  contactMode === 'new'
                    ? 'bg-primary text-white'
                    : 'bg-surface-subtle text-ink-muted'
                }`}
              >
                {t('Create New Contact')}
              </button>
              <button
                type="button"
                onClick={() => setContactMode('existing')}
                className={`px-3 py-1 rounded-md text-xs font-medium cursor-pointer ${
                  contactMode === 'existing'
                    ? 'bg-primary text-white'
                    : 'bg-surface-subtle text-ink-muted'
                }`}
              >
                {t('Link Existing Party')}
              </button>
            </div>
          )}

          {contactMode === 'new' ? (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <Field label={t('Full Name')} required>
                <Input
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Aysel Huseynova"
                  required
                />
              </Field>
              <Field label={t('Phone')}>
                <Input
                  value={newPhone}
                  onChange={(e) => setNewPhone(e.target.value)}
                  placeholder="+994 50 123 45 67"
                />
              </Field>
              <Field label={t('Email')}>
                <Input
                  type="email"
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  placeholder="student@example.az"
                />
              </Field>
            </div>
          ) : (
            <Field label={t('Contact / Party')} required>
              <Select value={partyId} onChange={(e) => setPartyId(e.target.value)} required>
                <option value="">—</option>
                {(partiesQ.data ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            </Field>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t('Stage')}>
              <Select value={stage} onChange={(e) => setStage(e.target.value as StudentStage)}>
                {STAGES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={t('Current School')}>
              <Input
                value={school}
                onChange={(e) => setSchool(e.target.value)}
                placeholder="Baku European Lyceum"
              />
            </Field>
            <Field label={t('Advisor')}>
              <Input
                value={advisorName}
                onChange={(e) => setAdvisorName(e.target.value)}
                placeholder="Leyla Aliyeva"
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Field label="GPA">
              <Input value={gpa} onChange={(e) => setGpa(e.target.value)} placeholder="92.5" />
            </Field>
            <Field label={t('GPA Scale')}>
              <Input
                value={gpaScale}
                onChange={(e) => setGpaScale(e.target.value)}
                placeholder="100"
              />
            </Field>
            <Field label={t('Target Intake')}>
              <Input
                value={targetIntake}
                onChange={(e) => setTargetIntake(e.target.value)}
                placeholder="Fall 2027"
              />
            </Field>
            <Field label={t('Preferred Subject')}>
              <Input
                value={preferredSubject}
                onChange={(e) => setPreferredSubject(e.target.value)}
                placeholder="Computer Science / IELTS"
              />
            </Field>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={createStudent.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Student 360 Dossier & Document Vault Modal */}
      <Modal
        open={Boolean(selectedId && activeStudent)}
        onClose={() => setSelectedId(null)}
        title={
          activeStudent
            ? `${activeStudent.reference} — ${partyById.get(activeStudent.party_id)?.name ?? t('Student')}`
            : ''
        }
        size="xl"
      >
        {activeStudent && (
          <div className="space-y-4">
            {/* Lifecycle StatusBar + Stage Switcher */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <StatusBar
                steps={STAGES.map((s) => ({ id: s, label: s }))}
                current={activeStudent.stage}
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
                    onChange={(e) =>
                      updateStudentMut.mutate({
                        student: activeStudent,
                        body: { stage: e.target.value as StudentStage },
                      })
                    }
                  >
                    {STAGES.map((s) => (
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
                  <span className="text-lg font-bold text-primary tabular-nums">
                    {readinessPct}%
                  </span>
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
                <div className="text-[11px] text-ink-muted truncate">
                  {t('Active enrollments')}
                </div>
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
                  <div className="font-medium text-ink">
                    {activeStudent.preferred_subject || '—'}
                  </div>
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

            {/* TAB 1: Per-Student Application Document Vault */}
            {sheetTab === 'vault' && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs text-ink-muted">
                    {t(
                      'Drag & drop a PDF or scan directly onto any document row to store it in this student’s vault.',
                    )}
                  </p>
                  {canWrite && (
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={populateChecklist.isPending}
                      onClick={() => populateChecklist.mutate()}
                    >
                      <IconSparkles size={14} />
                      {t('Populate Standard Checklist')}
                    </Button>
                  )}
                </div>

                {activeDocs.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border-strong p-6 text-center space-y-2">
                    <p className="text-xs text-ink-muted">
                      {t('No application documents in this student’s base yet.')}
                    </p>
                    {canWrite && (
                      <Button
                        size="sm"
                        variant="primary"
                        onClick={() => populateChecklist.mutate()}
                        disabled={populateChecklist.isPending}
                      >
                        <IconSparkles size={14} />
                        {t('Populate Standard Checklist')}
                      </Button>
                    )}
                  </div>
                ) : (
                  <div className="divide-y divide-border border border-border rounded-lg overflow-hidden">
                    {activeDocs.map((d) => {
                      const linkedAtt = d.attachment_id ? attachmentById.get(d.attachment_id) : null;
                      const expState = isExpiringSoon(d.expiry_date);
                      const isOver = dragDocId === d.id;
                      const isUploading = uploadingDocId === d.id;
                      return (
                        <div
                          key={d.id}
                          onDragOver={(e) => {
                            if (!canWrite) return;
                            e.preventDefault();
                            setDragDocId(d.id);
                          }}
                          onDragLeave={() => setDragDocId(null)}
                          onDrop={(e) => handleDocFileDrop(e, d.id)}
                          className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-xs transition-colors ${
                            isOver ? 'bg-primary-soft ring-2 ring-inset ring-primary' : 'bg-surface'
                          }`}
                        >
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <div className="flex flex-wrap items-center gap-2">
                              <Badge tone="primary">{d.document_type.toUpperCase()}</Badge>
                              <span className="font-medium text-ink">{d.title}</span>
                              {expState === 'expired' && (
                                <Badge tone="danger">{t('Expired')}</Badge>
                              )}
                              {expState === 'soon' && (
                                <Badge tone="warning">
                                  {t('Expires')} {d.expiry_date}
                                </Badge>
                              )}
                              {!expState && d.expiry_date && (
                                <span className="text-[11px] text-ink-subtle tabular-nums">
                                  {t('Exp')}: {d.expiry_date}
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] text-ink-muted flex items-center gap-2">
                              {linkedAtt ? (
                                <a
                                  href={`/api/v1/attachments/${linkedAtt.id}/download`}
                                  download={linkedAtt.filename}
                                  className="inline-flex items-center gap-1 text-primary hover:underline font-medium"
                                >
                                  <IconFileCheck size={13} />
                                  {linkedAtt.filename}
                                  <IconDownload size={12} />
                                </a>
                              ) : d.attachment_id ? (
                                <a
                                  href={`/api/v1/attachments/${d.attachment_id}/download`}
                                  className="inline-flex items-center gap-1 text-primary hover:underline font-medium"
                                >
                                  <IconFileCheck size={13} />
                                  {t('Download stored file')}
                                </a>
                              ) : (
                                <span className="text-ink-subtle">
                                  {isOver
                                    ? t('Drop file to attach…')
                                    : t('No file stored yet — drop PDF/image here')}
                                </span>
                              )}
                            </div>
                          </div>

                          <div className="flex items-center gap-1.5 shrink-0">
                            {canWrite && (
                              <label className="inline-flex items-center gap-1 h-7 px-2 rounded-md border border-border bg-surface-subtle text-[11px] font-medium text-ink hover:border-primary cursor-pointer">
                                <IconUpload size={13} />
                                <span>
                                  {isUploading
                                    ? '…'
                                    : d.attachment_id
                                      ? t('Replace')
                                      : t('Upload')}
                                </span>
                                <input
                                  type="file"
                                  className="hidden"
                                  onChange={(e) => handleDocFileInput(e, d.id)}
                                />
                              </label>
                            )}
                            <Badge tone={d.verified ? 'success' : 'warning'}>
                              {d.verified ? t('Verified') : t('Pending')}
                            </Badge>
                            {canWrite && (
                              <>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() =>
                                    verifyDoc.mutate({ docId: d.id, verified: !d.verified })
                                  }
                                >
                                  <IconCheck size={13} />
                                  {d.verified ? t('Unverify') : t('Verify')}
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  title={t('Delete')}
                                  onClick={() => deleteDoc.mutate(d.id)}
                                >
                                  <IconTrash size={13} className="text-danger" />
                                </Button>
                              </>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                {canWrite && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      addDoc.mutate();
                    }}
                    className="flex flex-wrap items-end gap-2 rounded-lg border border-border bg-surface-subtle/40 p-3"
                  >
                    <Field label={t('Type')}>
                      <Select
                        className="w-36"
                        value={docType}
                        onChange={(e) => setDocType(e.target.value as DocumentType)}
                      >
                        {DOC_TYPES.map((dt) => (
                          <option key={dt} value={dt}>
                            {dt}
                          </option>
                        ))}
                      </Select>
                    </Field>
                    <div className="flex-1 min-w-[180px]">
                      <Field label={t('Document Title')}>
                        <Input
                          value={docTitle}
                          onChange={(e) => setDocTitle(e.target.value)}
                          placeholder="Visa Approval / Scholarship Letter"
                          required
                        />
                      </Field>
                    </div>
                    <Field label={t('Expiry Date')}>
                      <Input
                        type="date"
                        className="w-36"
                        value={docExpiry}
                        onChange={(e) => setDocExpiry(e.target.value)}
                      />
                    </Field>
                    <Button type="submit" variant="primary" disabled={addDoc.isPending}>
                      <IconPlus size={14} />
                      {t('Add Document')}
                    </Button>
                  </form>
                )}
              </div>
            )}

            {/* TAB 2: Exam Scores */}
            {sheetTab === 'scores' && (
              <div className="space-y-3">
                {activeScores.length === 0 ? (
                  <p className="text-xs text-ink-muted py-4 text-center">
                    {t('No exam scores recorded yet (IELTS, SAT, TOEFL, DİM, YKS).')}
                  </p>
                ) : (
                  <div className="overflow-x-auto border border-border rounded-lg">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="bg-surface-subtle/60 text-left text-[11px] uppercase text-ink-muted border-b border-border">
                          <th className="py-2 px-3">{t('Exam')}</th>
                          <th className="py-2 px-3">{t('Score')}</th>
                          <th className="py-2 px-3">{t('Sections')}</th>
                          <th className="py-2 px-3">{t('Valid Until')}</th>
                          <th className="py-2 px-3 text-right">{t('Actions')}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {activeScores.map((sc) => (
                          <tr key={sc.id}>
                            <td className="py-2 px-3 font-semibold uppercase">{sc.exam_type}</td>
                            <td className="py-2 px-3 font-mono font-semibold text-primary tabular-nums">
                              {Number(sc.score).toFixed(1)}
                              {sc.max_score ? ` / ${Number(sc.max_score).toFixed(0)}` : ''}
                            </td>
                            <td className="py-2 px-3 text-ink-muted tabular-nums">
                              {[
                                sc.reading && `R:${Number(sc.reading)}`,
                                sc.listening && `L:${Number(sc.listening)}`,
                                sc.writing && `W:${Number(sc.writing)}`,
                                sc.speaking && `S:${Number(sc.speaking)}`,
                                sc.math && `Math:${Number(sc.math)}`,
                              ]
                                .filter(Boolean)
                                .join(' · ') || '—'}
                            </td>
                            <td className="py-2 px-3 text-ink-muted tabular-nums">
                              {sc.valid_until || '—'}
                            </td>
                            <td className="py-2 px-3 text-right">
                              {canWrite && (
                                <button
                                  type="button"
                                  onClick={() => deleteScore.mutate(sc.id)}
                                  className="text-danger hover:underline inline-flex items-center gap-1 cursor-pointer"
                                  aria-label="Delete score"
                                >
                                  <IconTrash size={13} />
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {canWrite && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      addScore.mutate();
                    }}
                    className="rounded-lg border border-border bg-surface-subtle/40 p-3 space-y-2.5"
                  >
                    <div className="text-xs font-semibold text-ink">{t('Add Exam Score')}</div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      <Field label={t('Exam')}>
                        <Select
                          value={examType}
                          onChange={(e) => setExamType(e.target.value as ExamType)}
                        >
                          {EXAM_TYPES.map((ex) => (
                            <option key={ex} value={ex}>
                              {ex.toUpperCase()}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Field label={t('Score')} required>
                        <Input
                          value={scoreVal}
                          onChange={(e) => setScoreVal(e.target.value)}
                          placeholder="7.0 / 1320"
                          required
                        />
                      </Field>
                      <Field label={t('Max Score')}>
                        <Input
                          value={maxScore}
                          onChange={(e) => setMaxScore(e.target.value)}
                          placeholder="9.0 / 1600"
                        />
                      </Field>
                      <Field label={t('Valid Until')}>
                        <Input
                          type="date"
                          value={validUntil}
                          onChange={(e) => setValidUntil(e.target.value)}
                        />
                      </Field>
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                      <Field label="Reading">
                        <Input
                          value={secR}
                          onChange={(e) => setSecR(e.target.value)}
                          placeholder="7.0 / 620"
                        />
                      </Field>
                      <Field label="Listening">
                        <Input
                          value={secL}
                          onChange={(e) => setSecL(e.target.value)}
                          placeholder="7.5"
                        />
                      </Field>
                      <Field label="Writing">
                        <Input
                          value={secW}
                          onChange={(e) => setSecW(e.target.value)}
                          placeholder="6.5"
                        />
                      </Field>
                      <Field label="Speaking">
                        <Input
                          value={secS}
                          onChange={(e) => setSecS(e.target.value)}
                          placeholder="7.0"
                        />
                      </Field>
                      <Field label="Math">
                        <Input
                          value={secM}
                          onChange={(e) => setSecM(e.target.value)}
                          placeholder="660"
                        />
                      </Field>
                    </div>
                    <div className="flex justify-end">
                      <Button type="submit" variant="primary" disabled={addScore.isPending}>
                        <IconPlus size={14} />
                        {t('Add Score')}
                      </Button>
                    </div>
                  </form>
                )}
              </div>
            )}

            {/* TAB 3: Enrolled Courses & Study Abroad Applications */}
            {sheetTab === 'academics' && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="rounded-lg border border-border p-3 space-y-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                    <IconBook size={15} className="text-primary" />
                    {t('Courses & Groups')} ({(studentEnrollmentsQ.data ?? []).length})
                  </div>
                  {(studentEnrollmentsQ.data ?? []).length === 0 ? (
                    <p className="text-xs text-ink-muted py-3">{t('No course enrollments yet.')}</p>
                  ) : (
                    <div className="divide-y divide-border">
                      {(studentEnrollmentsQ.data ?? []).map((enr) => {
                        const coh = cohortById.get(enr.cohort_id);
                        return (
                          <div key={enr.id} className="py-2 flex items-center justify-between text-xs">
                            <div>
                              <div className="font-medium text-ink">
                                {coh ? `${coh.code} · ${coh.name}` : enr.cohort_id.slice(0, 8)}
                              </div>
                              <div className="text-ink-muted">
                                {enr.enrolled_date} · {formatMoney(enr.agreed_fee, enr.currency)}
                              </div>
                            </div>
                            <Badge tone={enr.invoice_id ? 'success' : 'neutral'}>
                              {enr.invoice_id ? t('Invoiced') : enr.status}
                            </Badge>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className="rounded-lg border border-border p-3 space-y-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                    <IconWorld size={15} className="text-primary" />
                    {t('Applications')} ({(studentAppsQ.data ?? []).length})
                  </div>
                  {(studentAppsQ.data ?? []).length === 0 ? (
                    <p className="text-xs text-ink-muted py-3">
                      {t('No university applications yet.')}
                    </p>
                  ) : (
                    <div className="divide-y divide-border">
                      {(studentAppsQ.data ?? []).map((app) => {
                        const p = progById.get(app.program_id);
                        const u = p ? uniById.get(p.university_id) : undefined;
                        return (
                          <div key={app.id} className="py-2 flex items-center justify-between gap-2 text-xs">
                            <div className="min-w-0">
                              <div className="font-medium text-ink truncate">
                                {u?.name ?? 'University'}
                              </div>
                              <div className="text-ink-muted truncate">{p?.name ?? ''}</div>
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <Badge tone="primary">{app.state.replace('_', ' ')}</Badge>
                              {app.fit_status !== 'not_run' && (
                                <Badge
                                  tone={
                                    app.fit_status === 'fit'
                                      ? 'success'
                                      : app.fit_status === 'below'
                                        ? 'danger'
                                        : 'warning'
                                  }
                                >
                                  {Number(app.fit_percent).toFixed(0)}%
                                </Badge>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* TAB 4: All Files & Audit Chatter */}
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
    </div>
  );
}
