import { IconDownload, IconPaperclip, IconTrash, IconUpload } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { ChangeEvent, DragEvent } from 'react';
import { api, extractErrorMessage, postMultipart } from '../api/client';
import type { components } from '../api/schema';
import { Alert, Button, QueryError } from './ui';
import { ConfirmDialog, useConfirm } from './ConfirmDialog';
import { useT } from '../i18n';

type AttachmentOut = components['schemas']['AttachmentOut'];

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function AttachmentsPanel({
  resourceType,
  resourceId,
  canWrite,
}: {
  resourceType: string;
  resourceId: string;
  canWrite: boolean;
}) {
  const { t, formatDate } = useT();
  const qc = useQueryClient();
  const [error, setError] = useState('');
  const [dragging, setDragging] = useState(false);
  const confirmDelete = useConfirm<AttachmentOut>();

  const listQ = useQuery({
    queryKey: ['attachments', resourceType, resourceId],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/attachments', {
        params: { query: { resource_type: resourceType, resource_id: resourceId } },
      });
      if (err) throw err;
      return data;
    },
  });

  const uploadMut = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append('resource_type', resourceType);
      fd.append('resource_id', resourceId);
      fd.append('file', file);
      return await postMultipart<AttachmentOut>('/api/v1/attachments', fd);
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['attachments', resourceType, resourceId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const deleteMut = useMutation({
    mutationFn: async (id: string) => {
      const { error: err } = await api.DELETE('/api/v1/attachments/{attachment_id}', {
        params: { path: { attachment_id: id } },
      });
      if (err) throw err;
    },
    onSuccess: () => {
      setError('');
      qc.invalidateQueries({ queryKey: ['attachments', resourceType, resourceId] });
    },
    onError: (err) => setError(extractErrorMessage(err)),
    onSettled: () => confirmDelete.close(),
  });

  function onFileChange(e: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files ?? []);
    for (const file of files) uploadMut.mutate(file);
    e.target.value = '';
  }

  function onDragOver(e: DragEvent<HTMLDivElement>) {
    if (!canWrite) return;
    e.preventDefault();
    setDragging(true);
  }

  function onDragLeave(e: DragEvent<HTMLDivElement>) {
    if (!canWrite) return;
    e.preventDefault();
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
      setDragging(false);
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    if (!canWrite) return;
    e.preventDefault();
    setDragging(false);
    const files = Array.from(e.dataTransfer.files ?? []);
    for (const file of files) uploadMut.mutate(file);
  }

  const items = listQ.data ?? [];

  return (
    <div
      className="space-y-3 border-t border-border pt-3 no-print"
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-ink">
          <IconPaperclip size={15} />
          <span>
            {t('Attachments')} ({items.length})
          </span>
        </div>
        {canWrite && (
          <label className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-md border border-border bg-surface text-xs font-medium text-ink hover:bg-surface-subtle cursor-pointer">
            <IconUpload size={13} />
            <span>{uploadMut.isPending ? '…' : t('Upload File')}</span>
            <input type="file" multiple className="hidden" onChange={onFileChange} />
          </label>
        )}
      </div>

      {canWrite && (
        <label
          className={`flex flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed px-4 py-4 text-center text-xs transition-colors cursor-pointer ${
            dragging
              ? 'border-primary bg-primary-soft text-primary'
              : 'border-border-strong bg-surface-subtle/50 text-ink-muted hover:border-primary/60'
          }`}
        >
          <IconUpload size={18} className={dragging ? 'text-primary' : 'text-ink-subtle'} />
          <span className="font-medium text-ink">
            {uploadMut.isPending
              ? t('Uploading…')
              : t('Drag & drop files here, or click to browse')}
          </span>
          <span className="text-[11px] text-ink-subtle">PDF, JPG, PNG, DOCX, XLSX · max 10 MB</span>
          <input type="file" multiple className="hidden" onChange={onFileChange} />
        </label>
      )}

      {error && <Alert>{error}</Alert>}

      {listQ.isError && (
        <QueryError
          error={listQ.error}
          onRetry={() => void listQ.refetch()}
          retryLabel={t('Retry')}
        />
      )}

      {items.length === 0 && !listQ.isLoading && !listQ.isError ? (
        <div className="text-xs text-ink-muted">{t('No attachments yet.')}</div>
      ) : (
        <div className="divide-y divide-border rounded-md border border-border">
          {items.map((att) => (
            <div
              key={att.id}
              className="px-3 py-2 flex items-center justify-between gap-2 text-xs"
            >
              <div className="min-w-0">
                <div className="font-medium text-ink truncate">{att.filename}</div>
                <div className="text-ink-muted tabular-nums">
                  {formatSize(att.size_bytes)} · {formatDate(att.created_at)}
                </div>
              </div>
              <div className="inline-flex items-center gap-1 shrink-0">
                <a
                  href={`/api/v1/attachments/${att.id}/download`}
                  download={att.filename}
                  className="inline-flex items-center justify-center h-7 w-7 rounded hover:bg-surface-subtle text-ink-muted hover:text-ink"
                  title="Download"
                >
                  <IconDownload size={14} />
                </a>
                {canWrite && (
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={deleteMut.isPending}
                    onClick={() => confirmDelete.ask(att)}
                    title={t('Delete')}
                  >
                    <IconTrash size={14} />
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      <ConfirmDialog
        open={confirmDelete.target !== null}
        title={t('Delete Attachment')}
        message={
          <>
            {t('Are you sure you want to permanently delete this attachment? This action cannot be undone.')}
            {confirmDelete.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmDelete.target.filename}
              </span>
            )}
          </>
        }
        confirmLabel={t('Delete')}
        variant="danger"
        loading={deleteMut.isPending}
        onCancel={confirmDelete.close}
        onConfirm={() => {
          if (confirmDelete.target) deleteMut.mutate(confirmDelete.target.id);
        }}
      />
    </div>
  );
}
