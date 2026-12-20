import {
  IconExternalLink,
  IconPlus,
  IconSearch,
  IconSparkles,
  IconTrash,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../api/client';
import type { components } from '../../api/schema';
import { formatMoney } from '../../components/money';
import { safeUrl } from '../../components/safeUrl';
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
import { useDebouncedValue } from '../../components/useDebouncedValue';
import { useT } from '../../i18n';

type DegreeLevel = components['schemas']['ProgramCreate']['degree_level'];
type ExamType = components['schemas']['ProgramRequirementItem']['exam_type'];

interface ReqDraft {
  exam_type: ExamType;
  minimum_score: string;
  minimum_section_score: string;
  alternative_group: string;
}

const EXAM_TYPES: readonly ExamType[] = [
  'ielts',
  'toefl',
  'sat',
  'til_i',
  'gpa_100',
  'yks_tyt',
  'yks_say',
  'dim',
  'other',
];

export function UniversitiesPage({ permissions }: { permissions: string[] }) {
  const { t } = useT();
  const qc = useQueryClient();
  const canWrite = permissions.includes('education.abroad.write');

  const [search, setSearch] = useState('');
  const debouncedSearch = useDebouncedValue(search, 300);
  const [selectedUniId, setSelectedUniId] = useState<string>('');
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');

  // University modal
  const [uniOpen, setUniOpen] = useState(false);
  const [uName, setUName] = useState('');
  const [uCountry, setUCountry] = useState('');
  const [uCity, setUCity] = useState('');
  const [uWebsite, setUWebsite] = useState('');
  const [uRank, setURank] = useState('');
  const [uComm, setUComm] = useState('10');

  // Program modal
  const [progOpen, setProgOpen] = useState(false);
  const [pUniId, setPUniId] = useState('');
  const [pName, setPName] = useState('');
  const [pDegree, setPDegree] = useState<DegreeLevel>('bachelor');
  const [pLang, setPLang] = useState('English');
  const [pYear, setPYear] = useState('2026/2027');
  const [pTuitionMin, setPTuitionMin] = useState('3500');
  const [pTuitionMax, setPTuitionMax] = useState('7000');
  const [pCurrency, setPCurrency] = useState('EUR');
  const [pLivingMin, setPLivingMin] = useState('800');
  const [pLivingMax, setPLivingMax] = useState('1200');
  const [pCriteria, setPCriteria] = useState('');
  const [pReqs, setPReqs] = useState<ReqDraft[]>([
    { exam_type: 'ielts', minimum_score: '6.0', minimum_section_score: '5.5', alternative_group: '' },
  ]);

  const unisQ = useQuery({
    queryKey: ['education', 'universities', debouncedSearch],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/universities', {
        params: { query: { search: debouncedSearch.trim() || undefined } },
      });
      if (err) throw err;
      return data;
    },
  });

  const progsQ = useQuery({
    queryKey: ['education', 'programs', selectedUniId],
    queryFn: async () => {
      const { data, error: err } = await api.GET('/api/v1/education/programs', {
        params: { query: { university_id: selectedUniId || undefined } },
      });
      if (err) throw err;
      return data;
    },
  });

  const seedSamples = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/education/universities/seed-samples');
      if (err) throw err;
      return data;
    },
    onSuccess: (rows) => {
      qc.invalidateQueries({ queryKey: ['education', 'universities'] });
      qc.invalidateQueries({ queryKey: ['education', 'programs'] });
      setInfo(`${t('Sample EU universities loaded')}: ${rows.length}`);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createUni = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/education/universities', {
        body: {
          name: uName.trim(),
          country: uCountry.trim(),
          city: uCity.trim() || null,
          website: uWebsite.trim() || null,
          ranking_system: 'QS World University Rankings',
          ranking_year: 2027,
          ranking_position: uRank ? Number(uRank) : null,
          commission_rate_percent: uComm.trim() || '0',
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'universities'] });
      setUniOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const createProg = useMutation({
    mutationFn: async () => {
      const { data, error: err } = await api.POST('/api/v1/education/programs', {
        body: {
          university_id: pUniId,
          name: pName.trim(),
          degree_level: pDegree,
          study_language: pLang.trim() || 'English',
          academic_year: pYear.trim() || '2026/2027',
          tuition_min: pTuitionMin.trim() || '0',
          tuition_max: pTuitionMax.trim() || '0',
          currency: pCurrency.trim().toUpperCase(),
          living_month_min: pLivingMin.trim() || '0',
          living_month_max: pLivingMax.trim() || '0',
          admission_criteria: pCriteria.trim() || null,
          requirements: pReqs
            .filter((r) => r.minimum_score.trim() !== '')
            .map((r) => ({
              exam_type: r.exam_type,
              minimum_score: r.minimum_score.trim(),
              minimum_section_score: r.minimum_section_score.trim() || null,
              alternative_group: r.alternative_group.trim() || null,
            })),
        },
      });
      if (err) throw err;
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['education', 'programs'] });
      setProgOpen(false);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  const unis = unisQ.data ?? [];
  const progs = progsQ.data ?? [];
  const uniById = new Map(unis.map((u) => [u.id, u]));

  return (
    <div className="space-y-5">
      <PageHeader
        pretitle={t('Education')}
        title={t('Partner Universities')}
        actions={
          canWrite ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setError('');
                  setInfo('');
                  seedSamples.mutate();
                }}
                disabled={seedSamples.isPending}
              >
                <IconSparkles size={15} />
                {t('Seed Sample EU Universities')}
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  setError('');
                  setPUniId(selectedUniId || unis[0]?.id || '');
                  setPName('');
                  setProgOpen(true);
                }}
              >
                <IconPlus size={15} />
                {t('New Program')}
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  setError('');
                  setUName('');
                  setUCountry('');
                  setUCity('');
                  setUWebsite('');
                  setURank('');
                  setUniOpen(true);
                }}
              >
                <IconPlus size={15} />
                {t('New University')}
              </Button>
            </div>
          ) : undefined
        }
      />

      {error && !uniOpen && !progOpen && <Alert>{error}</Alert>}
      {info && <Alert tone="success">{info}</Alert>}

      {/* Partner Universities */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-border">
          <div className="relative flex-1 min-w-[200px] max-w-xs">
            <IconSearch
              size={14}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-muted"
            />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('Search university or city…')}
              className="pl-8"
            />
          </div>
          {selectedUniId && (
            <Button variant="secondary" onClick={() => setSelectedUniId('')}>
              {t('Show All Programs')}
            </Button>
          )}
        </div>

        {unisQ.isError && (
          <QueryError
            error={unisQ.error}
            onRetry={() => void unisQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}

        {unis.length === 0 && !unisQ.isLoading && !unisQ.isError ? (
          <EmptyState
            title={t('No partner universities yet')}
            description={t('Click "Seed Sample EU Universities" or add your agency partner universities.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-canvas/60 text-left text-[11px] uppercase tracking-wider text-ink-muted">
                  <th className="py-2.5 px-4">{t('University')}</th>
                  <th className="py-2.5 px-4">{t('Location')}</th>
                  <th className="py-2.5 px-4">{t('QS Ranking')}</th>
                  <th className="py-2.5 px-4 text-right">{t('Commission %')}</th>
                  <th className="py-2.5 px-4 text-right">{t('Website')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {unis.map((u) => {
                  const selected = selectedUniId === u.id;
                  return (
                    <tr
                      key={u.id}
                      onClick={() => setSelectedUniId(selected ? '' : u.id)}
                      className={`cursor-pointer ${
                        selected ? 'bg-primary/5' : 'hover:bg-canvas/40'
                      }`}
                    >
                      <td className="py-2.5 px-4 font-medium text-ink">{u.name}</td>
                      <td className="py-2.5 px-4 text-xs text-ink-muted">
                        {[u.city, u.country].filter(Boolean).join(', ')}
                      </td>
                      <td className="py-2.5 px-4 text-xs">
                        {u.ranking_position ? (
                          <Badge tone="primary">
                            #{u.ranking_position} ({u.ranking_year ?? 2027})
                          </Badge>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="py-2.5 px-4 text-right font-mono text-xs font-semibold">
                        {Number(u.commission_rate_percent).toFixed(1)}%
                      </td>
                      <td className="py-2.5 px-4 text-right text-xs">
                        {(() => {
                          const safeHref = safeUrl(u.website);
                          return safeHref ? (
                            <a
                              href={safeHref}
                              target="_blank"
                              rel="noopener noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="inline-flex items-center gap-1 text-primary hover:underline"
                            >
                              {t('Visit')}
                              <IconExternalLink size={12} />
                            </a>
                          ) : (
                            '—'
                          );
                        })()}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Degree Programs & Requirements */}
      <Card>
        <div className="px-4 py-3 border-b border-border flex items-center justify-between">
          <div className="text-sm font-semibold text-ink">
            {t('Degree Programs & Score Requirements')}
            {selectedUniId && uniById.get(selectedUniId)
              ? ` — ${uniById.get(selectedUniId)!.name}`
              : ''}
          </div>
          <span className="text-xs text-ink-muted">{progs.length}</span>
        </div>
        {progsQ.isError && (
          <QueryError
            error={progsQ.error}
            onRetry={() => void progsQ.refetch()}
            retryLabel={t('Retry')}
          />
        )}
        {progs.length === 0 && !progsQ.isLoading && !progsQ.isError ? (
          <EmptyState
            title={t('No programs found')}
            description={t('Add degree programs with tuition ranges and minimum IELTS/SAT requirements.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-canvas/60 text-left text-[11px] uppercase tracking-wider text-ink-muted">
                  <th className="py-2.5 px-4">{t('Program')}</th>
                  <th className="py-2.5 px-4">{t('Degree & Language')}</th>
                  <th className="py-2.5 px-4">{t('Annual Tuition')}</th>
                  <th className="py-2.5 px-4">{t('Living / Month')}</th>
                  <th className="py-2.5 px-4">{t('Score Thresholds')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {progs.map((p) => {
                  const uni = uniById.get(p.university_id);
                  return (
                    <tr key={p.id}>
                      <td className="py-2.5 px-4">
                        <div className="font-medium text-ink">{p.name}</div>
                        <div className="text-xs text-ink-muted">
                          {uni?.name ?? ''} · {p.academic_year}
                        </div>
                      </td>
                      <td className="py-2.5 px-4 text-xs">
                        <Badge tone="neutral">{p.degree_level}</Badge>
                        <div className="text-ink-muted mt-0.5">{p.study_language}</div>
                      </td>
                      <td className="py-2.5 px-4 font-mono text-xs">
                        {formatMoney(p.tuition_min, p.currency)} –{' '}
                        {formatMoney(p.tuition_max, p.currency)}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-xs text-ink-muted">
                        {formatMoney(p.living_month_min, p.currency)} –{' '}
                        {formatMoney(p.living_month_max, p.currency)}
                      </td>
                      <td className="py-2.5 px-4">
                        <div className="flex flex-wrap gap-1">
                          {(p.requirements_json ?? []).map((r, idx) => (
                            <Badge key={idx} tone="primary">
                              {String(r.exam_type ?? '').toUpperCase()} ≥ {String(r.minimum_score)}
                              {r.minimum_section_score
                                ? ` (sec ${String(r.minimum_section_score)})`
                                : ''}
                              {r.alternative_group ? ` [${String(r.alternative_group)}]` : ''}
                            </Badge>
                          ))}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* New University Modal */}
      <Modal
        open={uniOpen}
        onClose={() => {
          setError('');
          setUniOpen(false);
        }}
        title={t('New University')}
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createUni.mutate();
          }}
          className="space-y-3"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('University Name')}>
            <Input value={uName} onChange={(e) => setUName(e.target.value)} required />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('Country')}>
              <Input value={uCountry} onChange={(e) => setUCountry(e.target.value)} required />
            </Field>
            <Field label={t('City')}>
              <Input value={uCity} onChange={(e) => setUCity(e.target.value)} />
            </Field>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label={t('QS Rank')}>
              <Input type="number" value={uRank} onChange={(e) => setURank(e.target.value)} />
            </Field>
            <Field label={t('Commission %')}>
              <Input value={uComm} onChange={(e) => setUComm(e.target.value)} />
            </Field>
            <Field label={t('Website')}>
              <Input
                type="url"
                value={uWebsite}
                onChange={(e) => setUWebsite(e.target.value)}
                placeholder="https://…"
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setError('');
                setUniOpen(false);
              }}
            >
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={createUni.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>

      {/* New Program Modal */}
      <Modal
        open={progOpen}
        onClose={() => {
          setError('');
          setProgOpen(false);
        }}
        title={t('New Program')}
        size="lg"
      >
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            setError('');
            createProg.mutate();
          }}
          className="space-y-3"
        >
          {error && <Alert>{error}</Alert>}
          <Field label={t('University')}>
            <Select value={pUniId} onChange={(e) => setPUniId(e.target.value)} required>
              <option value="">—</option>
              {unis.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.country})
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <Field label={t('Program Name')}>
                <Input value={pName} onChange={(e) => setPName(e.target.value)} required />
              </Field>
            </div>
            <Field label={t('Degree')}>
              <Select value={pDegree} onChange={(e) => setPDegree(e.target.value as DegreeLevel)}>
                <option value="bachelor">Bachelor</option>
                <option value="master">Master</option>
                <option value="foundation">Foundation</option>
                <option value="language">Language</option>
                <option value="other">Other</option>
              </Select>
            </Field>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label={t('Language')}>
              <Input value={pLang} onChange={(e) => setPLang(e.target.value)} />
            </Field>
            <Field label={t('Academic Year')}>
              <Input value={pYear} onChange={(e) => setPYear(e.target.value)} />
            </Field>
            <Field label={t('Currency')}>
              <Input value={pCurrency} onChange={(e) => setPCurrency(e.target.value)} maxLength={3} />
            </Field>
          </div>
          <div className="grid grid-cols-4 gap-3">
            <Field label={t('Tuition Min')}>
              <Input value={pTuitionMin} onChange={(e) => setPTuitionMin(e.target.value)} />
            </Field>
            <Field label={t('Tuition Max')}>
              <Input value={pTuitionMax} onChange={(e) => setPTuitionMax(e.target.value)} />
            </Field>
            <Field label={t('Living / Mo Min')}>
              <Input value={pLivingMin} onChange={(e) => setPLivingMin(e.target.value)} />
            </Field>
            <Field label={t('Living / Mo Max')}>
              <Input value={pLivingMax} onChange={(e) => setPLivingMax(e.target.value)} />
            </Field>
          </div>
          <Field label={t('Admission Criteria')}>
            <Input
              value={pCriteria}
              onChange={(e) => setPCriteria(e.target.value)}
              placeholder="High school diploma + IELTS 6.0"
            />
          </Field>

          <div className="space-y-2 rounded-lg border border-border bg-canvas/40 p-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-ink">{t('Score Thresholds')}</span>
              <Button
                type="button"
                variant="secondary"
                onClick={() =>
                  setPReqs((prev) => [
                    ...prev,
                    {
                      exam_type: 'sat',
                      minimum_score: '1200',
                      minimum_section_score: '550',
                      alternative_group: '',
                    },
                  ])
                }
              >
                <IconPlus size={13} />
                {t('Add Rule')}
              </Button>
            </div>
            {pReqs.map((r, idx) => (
              <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                <div className="col-span-3">
                  <Select
                    value={r.exam_type}
                    onChange={(e) =>
                      setPReqs((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, exam_type: e.target.value as ExamType } : item,
                        ),
                      )
                    }
                  >
                    {EXAM_TYPES.map((ex) => (
                      <option key={ex} value={ex}>
                        {ex.toUpperCase()}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="col-span-3">
                  <Input
                    value={r.minimum_score}
                    onChange={(e) =>
                      setPReqs((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, minimum_score: e.target.value } : item,
                        ),
                      )
                    }
                    placeholder="Min score"
                  />
                </div>
                <div className="col-span-2">
                  <Input
                    value={r.minimum_section_score}
                    onChange={(e) =>
                      setPReqs((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, minimum_section_score: e.target.value } : item,
                        ),
                      )
                    }
                    placeholder="Min sec"
                  />
                </div>
                <div className="col-span-3">
                  <Input
                    value={r.alternative_group}
                    onChange={(e) =>
                      setPReqs((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, alternative_group: e.target.value } : item,
                        ),
                      )
                    }
                    placeholder="OR group"
                  />
                </div>
                <div className="col-span-1 text-right">
                  <button
                    type="button"
                    onClick={() => setPReqs((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-danger"
                  >
                    <IconTrash size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setError('');
                setProgOpen(false);
              }}
            >
              {t('Cancel')}
            </Button>
            <Button type="submit" variant="primary" disabled={createProg.isPending}>
              {t('Create')}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
