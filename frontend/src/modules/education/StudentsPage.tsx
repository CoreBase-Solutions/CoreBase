import { IconDownload, IconPlus, IconSearch } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../../api/client';
import { usePartiesLookup } from '../../api/queries';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  PageHeader,
  Pagination,
  QueryError,
} from '../../components/ui';
import { useDebouncedValue } from '../../components/useDebouncedValue';
import { useT } from '../../i18n';
import { StudentCreateModal } from './students/StudentCreateModal';
import { StudentDossierModal } from './students/StudentDossierModal';
import { ALL_STAGES } from './students/types';
import type { StudentOut, StudentStage } from './students/types';

const PAGE_SIZE = 20;

export function StudentsPage({
  permissions,
  activeCompanyId,
}: {
  permissions: string[];
  activeCompanyId: string | null;
}) {
  const { t } = useT();
  const canWrite = permissions.includes('education.student.write');
  const canCreateParty = permissions.includes('core.party.write');

  const [stageFilter, setStageFilter] = useState<'all' | StudentStage>('all');
  const [search, setSearch] = useState('');
  const debouncedSearch = useDebouncedValue(search, 300);
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const studentsQ = useQuery({
    queryKey: ['education', 'students', stageFilter, debouncedSearch, offset],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/students', {
        params: {
          query: {
            stage: stageFilter === 'all' ? undefined : stageFilter,
            search: debouncedSearch.trim() || undefined,
            limit: PAGE_SIZE,
            offset,
          },
        },
      });
      if (err) throw err;
      return data;
    },
  });

  const partiesQ = usePartiesLookup(permissions.includes('core.party.read'));

  const parties = partiesQ.data ?? [];
  const partyById = new Map(parties.map((p) => [p.id, p]));
  const items = studentsQ.data?.items ?? [];
  const total = studentsQ.data?.total ?? 0;
  const initialStudent = items.find((s) => s.id === selectedId) ?? null;

  function openStudentBase(st: StudentOut) {
    setSelectedId(st.id);
  }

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
              <Button variant="primary" onClick={() => setCreateOpen(true)}>
                <IconPlus size={15} />
                {t('New Student')}
              </Button>
            )}
          </div>
        }
      />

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
            {(['all', ...ALL_STAGES] as const).map((st) => (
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

        {studentsQ.isError && (
          <QueryError
            error={studentsQ.error}
            onRetry={() => void studentsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {items.length === 0 && !studentsQ.isLoading && !studentsQ.isError ? (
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

      {createOpen && (
        <StudentCreateModal
          open={createOpen}
          onClose={() => setCreateOpen(false)}
          onCreated={(created) => {
            setCreateOpen(false);
            setSelectedId(created.id);
          }}
          activeCompanyId={activeCompanyId}
          canCreateParty={canCreateParty}
          parties={parties}
        />
      )}

      <StudentDossierModal
        key={selectedId ?? 'closed'}
        studentId={selectedId}
        initialStudent={initialStudent}
        partyById={partyById}
        permissions={permissions}
        canWrite={canWrite}
        onClose={() => setSelectedId(null)}
      />
    </div>
  );
}
