import {
  IconCheck,
  IconDownload,
  IconFileCheck,
  IconPlus,
  IconSparkles,
  IconTrash,
  IconUpload,
} from '@tabler/icons-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { ChangeEvent, DragEvent } from 'react';
import { api, extractErrorMessage, postMultipart } from '../../../api/client';
import { ConfirmDialog, useConfirm } from '../../../components/ConfirmDialog';
import { Badge, Button, Field, Input, Select } from '../../../components/ui';
import { useT } from '../../../i18n';
import { DOC_TYPES, isExpiringSoon } from './types';
import type { AttachmentOut, DocumentType, StudentOut } from './types';

export function StudentDocumentVaultTab({
  student,
  attachments,
  canWrite,
  onError,
}: {
  student: StudentOut;
  attachments: AttachmentOut[];
  canWrite: boolean;
  onError: (msg: string) => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();

  const [dragDocId, setDragDocId] = useState<string | null>(null);
  const [uploadingDocId, setUploadingDocId] = useState<string | null>(null);
  const [docType, setDocType] = useState<DocumentType>('passport');
  const [docTitle, setDocTitle] = useState('');
  const [docExpiry, setDocExpiry] = useState('');
  const confirmDeleteDoc = useConfirm<{ id: string; title: string }>();

  const studentId = student.id;
  const activeDocs = student.documents ?? [];
  const attachmentById = new Map(attachments.map((a) => [a.id, a]));

  const addDoc = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST(
        '/api/v1/education/students/{student_id}/documents',
        {
          params: { path: { student_id: studentId } },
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
      onError('');
      setDocTitle('');
      setDocExpiry('');
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['education', 'student', studentId] });
    },
    onError: (err) => onError(extractErrorMessage(err)),
  });

  const populateChecklist = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST(
        '/api/v1/education/students/{student_id}/documents/populate-checklist',
        { params: { path: { student_id: studentId } } },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      onError('');
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['education', 'student', studentId] });
    },
    onError: (err) => onError(extractErrorMessage(err)),
  });

  const verifyDoc = useMutation({
    mutationFn: async ({ docId, verified }: { docId: string; verified: boolean }) => {
      const { data, error: err } = await api.PATCH(
        '/api/v1/education/students/{student_id}/documents/{doc_id}/verify',
        {
          params: { path: { student_id: studentId, doc_id: docId } },
          body: { verified },
        },
      );
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      onError('');
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['education', 'student', studentId] });
    },
    onError: (err) => onError(extractErrorMessage(err)),
  });

  const deleteDoc = useMutation({
    mutationFn: async (docId: string) => {
      const { error: err } = await api.DELETE(
        '/api/v1/education/students/{student_id}/documents/{doc_id}',
        { params: { path: { student_id: studentId, doc_id: docId } } },
      );
      if (err) throw err;
    },
    onSuccess: () => {
      onError('');
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['education', 'student', studentId] });
    },
    onError: (err) => onError(extractErrorMessage(err)),
    onSettled: () => confirmDeleteDoc.close(),
  });

  async function uploadAndLinkFile(targetStudentId: string, docId: string, file: File) {
    onError('');
    setUploadingDocId(docId);
    try {
      const fd = new FormData();
      fd.append('resource_type', 'student');
      fd.append('resource_id', targetStudentId);
      fd.append('file', file);
      const uploaded = await postMultipart<AttachmentOut>('/api/v1/attachments', fd);
      const { error: linkErr } = await api.PATCH(
        '/api/v1/education/students/{student_id}/documents/{doc_id}/attach',
        {
          params: { path: { student_id: targetStudentId, doc_id: docId } },
          body: { attachment_id: uploaded.id },
        },
      );
      if (linkErr) throw linkErr;
      await qc.invalidateQueries({ queryKey: ['education', 'student', targetStudentId] });
      await qc.invalidateQueries({ queryKey: ['education', 'students'] });
      await qc.invalidateQueries({ queryKey: ['attachments', 'student', targetStudentId] });
    } catch (err) {
      onError(extractErrorMessage(err));
    } finally {
      setUploadingDocId(null);
    }
  }

  function handleDocFileDrop(e: DragEvent<HTMLDivElement>, docId: string) {
    if (!canWrite) return;
    e.preventDefault();
    setDragDocId(null);
    const file = e.dataTransfer.files?.[0];
    if (file) void uploadAndLinkFile(studentId, docId, file);
  }

  function handleDocFileInput(e: ChangeEvent<HTMLInputElement>, docId: string) {
    const file = e.target.files?.[0];
    if (file) void uploadAndLinkFile(studentId, docId, file);
    e.target.value = '';
  }

  return (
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
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                    setDragDocId((prev) => (prev === d.id ? null : prev));
                  }
                }}
                onDrop={(e) => handleDocFileDrop(e, d.id)}
                className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-xs transition-colors ${
                  isOver ? 'bg-primary-soft ring-2 ring-inset ring-primary' : 'bg-surface'
                }`}
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="primary">{d.document_type.toUpperCase()}</Badge>
                    <span className="font-medium text-ink">{d.title}</span>
                    {expState === 'expired' && <Badge tone="danger">{t('Expired')}</Badge>}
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
                        {isUploading ? '…' : d.attachment_id ? t('Replace') : t('Upload')}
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
                        onClick={() => verifyDoc.mutate({ docId: d.id, verified: !d.verified })}
                      >
                        <IconCheck size={13} />
                        {d.verified ? t('Unverify') : t('Verify')}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        title={t('Delete')}
                        disabled={deleteDoc.isPending}
                        onClick={() => confirmDeleteDoc.ask({ id: d.id, title: d.title })}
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
            onError('');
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

      <ConfirmDialog
        open={confirmDeleteDoc.target !== null}
        title={t('Delete Student Document')}
        message={
          <>
            {t(
              'Are you sure you want to delete this student document? This action cannot be undone.',
            )}
            {confirmDeleteDoc.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmDeleteDoc.target.title}
              </span>
            )}
          </>
        }
        confirmLabel={t('Delete')}
        variant="danger"
        loading={deleteDoc.isPending}
        onCancel={confirmDeleteDoc.close}
        onConfirm={() => {
          if (confirmDeleteDoc.target) deleteDoc.mutate(confirmDeleteDoc.target.id);
        }}
      />
    </div>
  );
}
