import type { components } from '../../../api/schema';

export type StudentOut = components['schemas']['StudentOut'];
export type AttachmentOut = components['schemas']['AttachmentOut'];
export type PartyOut = components['schemas']['PartyOut'];
export type StudentStage = components['schemas']['StudentCreate']['stage'];
export type ExamType = components['schemas']['StudentScoreCreate']['exam_type'];
export type DocumentType = components['schemas']['StudentDocumentCreate']['document_type'];

export const PIPELINE_STAGES: readonly StudentStage[] = [
  'lead',
  'counselling',
  'active',
  'applied',
  'admitted',
  'visa',
  'enrolled',
  'graduated',
];

export const ALL_STAGES: readonly StudentStage[] = [...PIPELINE_STAGES, 'withdrawn'];

export const EXAM_TYPES: readonly ExamType[] = [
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

export const DOC_TYPES: readonly DocumentType[] = [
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

export function isExpiringSoon(expiry: string | null | undefined): 'expired' | 'soon' | null {
  if (!expiry) return null;
  const diffDays = (new Date(expiry).getTime() - Date.now()) / (1000 * 60 * 60 * 24);
  if (diffDays < 0) return 'expired';
  if (diffDays <= 60) return 'soon';
  return null;
}
