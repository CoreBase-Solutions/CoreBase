import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, extractErrorMessage } from '../../../api/client';
import { ConfirmDialog, useConfirm } from '../../../components/ConfirmDialog';
import { Button, Field, Input, Select } from '../../../components/ui';
import { useT } from '../../../i18n';
import { EXAM_TYPES } from './types';
import type { ExamType, StudentOut } from './types';

export function StudentScoresTab({
  student,
  canWrite,
  onError,
}: {
  student: StudentOut;
  canWrite: boolean;
  onError: (msg: string) => void;
}) {
  const { t } = useT();
  const qc = useQueryClient();

  const [examType, setExamType] = useState<ExamType>('ielts');
  const [scoreVal, setScoreVal] = useState('');
  const [maxScore, setMaxScore] = useState('');
  const [secR, setSecR] = useState('');
  const [secL, setSecL] = useState('');
  const [secW, setSecW] = useState('');
  const [secS, setSecS] = useState('');
  const [secM, setSecM] = useState('');
  const [validUntil, setValidUntil] = useState('');
  const confirmDeleteScore = useConfirm<{ id: string; label: string }>();

  const studentId = student.id;
  const activeScores = student.scores ?? [];

  const addScore = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/education/students/{student_id}/scores', {
        params: { path: { student_id: studentId } },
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
      onError('');
      setScoreVal('');
      setSecR('');
      setSecL('');
      setSecW('');
      setSecS('');
      setSecM('');
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['education', 'student', studentId] });
    },
    onError: (err) => onError(extractErrorMessage(err)),
  });

  const deleteScore = useMutation({
    mutationFn: async (scoreId: string) => {
      const { error: err } = await api.DELETE(
        '/api/v1/education/students/{student_id}/scores/{score_id}',
        { params: { path: { student_id: studentId, score_id: scoreId } } },
      );
      if (err) throw err;
    },
    onSuccess: () => {
      onError('');
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['education', 'student', studentId] });
    },
    onError: (err) => onError(extractErrorMessage(err)),
    onSettled: () => confirmDeleteScore.close(),
  });

  return (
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
                        disabled={deleteScore.isPending}
                        onClick={() =>
                          confirmDeleteScore.ask({
                            id: sc.id,
                            label: `${sc.exam_type.toUpperCase()} ${Number(sc.score).toFixed(1)}`,
                          })
                        }
                        className="text-danger hover:underline inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer"
                        aria-label={t('Delete Exam Score')}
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
            onError('');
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

      <ConfirmDialog
        open={confirmDeleteScore.target !== null}
        title={t('Delete Exam Score')}
        message={
          <>
            {t('Are you sure you want to delete this exam score? This action cannot be undone.')}
            {confirmDeleteScore.target && (
              <span className="block mt-1 font-medium text-ink">
                {confirmDeleteScore.target.label}
              </span>
            )}
          </>
        }
        confirmLabel={t('Delete')}
        variant="danger"
        loading={deleteScore.isPending}
        onCancel={confirmDeleteScore.close}
        onConfirm={() => {
          if (confirmDeleteScore.target) deleteScore.mutate(confirmDeleteScore.target.id);
        }}
      />
    </div>
  );
}
