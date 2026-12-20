import { IconBook, IconWorld } from '@tabler/icons-react';
import type { components } from '../../../api/schema';
import { formatMoney } from '../../../components/money';
import { Badge } from '../../../components/ui';
import { useT } from '../../../i18n';

type EnrollmentOut = components['schemas']['EnrollmentOut'];
type CohortOut = components['schemas']['CohortOut'];
type ApplicationOut = components['schemas']['ApplicationOut'];
type ProgramOut = components['schemas']['ProgramOut'];
type UniversityOut = components['schemas']['UniversityOut'];

export function StudentAcademicsTab({
  enrollments,
  cohorts,
  applications,
  programs,
  universities,
}: {
  enrollments: EnrollmentOut[];
  cohorts: CohortOut[];
  applications: ApplicationOut[];
  programs: ProgramOut[];
  universities: UniversityOut[];
}) {
  const { t } = useT();
  const cohortById = new Map(cohorts.map((c) => [c.id, c]));
  const progById = new Map(programs.map((p) => [p.id, p]));
  const uniById = new Map(universities.map((u) => [u.id, u]));

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className="rounded-lg border border-border p-3 space-y-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-ink">
          <IconBook size={15} className="text-primary" />
          {t('Courses & Groups')} ({enrollments.length})
        </div>
        {enrollments.length === 0 ? (
          <p className="text-xs text-ink-muted py-3">{t('No course enrollments yet.')}</p>
        ) : (
          <div className="divide-y divide-border">
            {enrollments.map((enr) => {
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
          {t('Applications')} ({applications.length})
        </div>
        {applications.length === 0 ? (
          <p className="text-xs text-ink-muted py-3">{t('No university applications yet.')}</p>
        ) : (
          <div className="divide-y divide-border">
            {applications.map((app) => {
              const p = progById.get(app.program_id);
              const u = p ? uniById.get(p.university_id) : undefined;
              return (
                <div key={app.id} className="py-2 flex items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <div className="font-medium text-ink truncate">
                      {u?.name ?? t('University')}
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
  );
}
