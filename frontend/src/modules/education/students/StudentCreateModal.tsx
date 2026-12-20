import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { api, extractErrorMessage } from '../../../api/client';
import { Alert, Button, Field, Input, Modal, Select } from '../../../components/ui';
import { useT } from '../../../i18n';
import { ALL_STAGES } from './types';
import type { PartyOut, StudentOut, StudentStage } from './types';

export function StudentCreateModal({
  open,
  onClose,
  onCreated,
  activeCompanyId,
  canCreateParty,
  parties,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (student: StudentOut) => void;
  activeCompanyId: string | null;
  canCreateParty: boolean;
  parties: PartyOut[];
}) {
  const { t } = useT();
  const qc = useQueryClient();

  const [error, setError] = useState('');
  const [contactMode, setContactMode] = useState<'existing' | 'new'>(
    canCreateParty ? 'new' : 'existing',
  );
  const [partyId, setPartyId] = useState(() => parties[0]?.id ?? '');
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
      void qc.invalidateQueries({ queryKey: ['education', 'students'] });
      void qc.invalidateQueries({ queryKey: ['parties'] });
      setError('');
      onCreated(created);
    },
    onError: (err) => setError(extractErrorMessage(err)),
  });

  function handleClose() {
    setError('');
    onClose();
  }

  function submitCreate(e: FormEvent) {
    e.preventDefault();
    setError('');
    createStudent.mutate();
  }

  return (
    <Modal open={open} onClose={handleClose} title={t('New Student')} size="lg">
      <form onSubmit={submitCreate} className="space-y-3">
        {error && <Alert>{error}</Alert>}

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
              {parties.map((p) => (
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
              {ALL_STAGES.map((s) => (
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
          <Button type="button" variant="secondary" onClick={handleClose}>
            {t('Cancel')}
          </Button>
          <Button type="submit" variant="primary" disabled={createStudent.isPending}>
            {t('Create')}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
