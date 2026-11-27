import type { Candidate, PipelineStage } from '../types';
import { getCandidateWorkState } from './candidateWork';
import type { BadgeProps } from '../components/ui/Badge';

export function stageLabel(stage: PipelineStage | string): string {
  if (stage === 'CANDIDATE_FORM' || stage === 'CALL_LETTER') return 'INITIAL REVIEW';
  if (stage === 'BRANCH_INTERVIEW' || stage === 'INTERVIEWS') return 'INTERVIEWS';
  if (stage === 'HO_HR_INTERVIEW' || stage === 'HO_DEPT_INTERVIEW' || stage === 'HO_INTERVIEWS') return 'INTERVIEWS';
  if (stage === 'HO_INTERVIEW_INTIMATION') return 'INTERVIEW INTIMATION';
  if (stage === 'CSS') return 'CSS';
  if (stage === 'SALARY_DETAILS') return 'SALARY SHEET';
  if (stage === 'OFFER_RESPONSE') return 'OFFER RESPONSE';
  if (stage === 'TEST') return 'TECHNICAL TEST';
  if (stage === 'SENT_TO_HO') return 'SENT TO HEAD OFFICE';
  return stage
    .replace(/_/g, ' ')
    .toUpperCase();
}

export function getStageBadgeVariant(stage: PipelineStage | string): BadgeProps['variant'] {
  if (stage === 'REJECTED') return 'destructive';
  if (stage === 'HIRED') return 'success';
  if (stage === 'ON_HOLD') return 'warning';
  if (stage === 'SENT_TO_HO') return 'info';
  if (stage === 'HO_INTERVIEW_INTIMATION') return 'info';
  if (stage === 'OFFER_RESPONSE') return 'info';
  return 'secondary';
}

const STAGE_PILL_CLASSES: Record<string, string> = {
  CALL_LETTER: 'border-slate-200 bg-slate-100 text-slate-700 font-semibold',
  CANDIDATE_FORM: 'border-slate-200 bg-slate-100 text-slate-700 font-semibold',
  SCREENING: 'border-slate-200 bg-slate-100 text-slate-700 font-semibold',
  INTERVIEWS: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  BRANCH_INTERVIEW: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  BRANCH_EVALUATION: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  HR_INTERVIEW: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  DEPARTMENT_INTERVIEW: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  HO_INTERVIEWS: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  HO_HR_INTERVIEW: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  HO_DEPT_INTERVIEW: 'border-indigo-200/80 bg-indigo-50 text-indigo-700 font-semibold',
  TEST: 'border-cyan-200/80 bg-cyan-50 text-cyan-700 font-semibold',
  BACKGROUND_VERIFICATION: 'border-teal-200/80 bg-teal-50 text-teal-700 font-semibold',
  APPLICATION: 'border-sky-200/80 bg-sky-50 text-sky-700 font-semibold',
  SENT_TO_HO: 'border-blue-200/80 bg-blue-50 text-blue-700 font-semibold',
  HO_INTERVIEW_INTIMATION: 'border-violet-200/80 bg-violet-50 text-violet-700 font-semibold',
  CSS: 'border-purple-200/80 bg-purple-50 text-purple-700 font-semibold',
  SALARY_DETAILS: 'border-orange-200/80 bg-orange-50 text-orange-700 font-semibold',
  FINAL_APPROVAL: 'border-yellow-200/90 bg-yellow-50 text-yellow-800 font-semibold',
  OFFER_RESPONSE: 'border-lime-200/90 bg-lime-50 text-lime-800 font-semibold',
  HIRED: 'border-emerald-200/80 bg-emerald-50 text-emerald-700 font-semibold',
  ON_HOLD: 'border-amber-200/90 bg-amber-50 text-amber-800 font-semibold',
  REJECTED: 'border-rose-200/80 bg-rose-50 text-rose-700 font-semibold',
};

export function getStagePillClass(stage: PipelineStage | string): string {
  return STAGE_PILL_CLASSES[String(stage)] ?? 'border-slate-200 bg-slate-100 text-slate-700 font-semibold';
}

export function stageColor(stage: PipelineStage): string {
  switch (stage) {
    case 'HIRED':
      return 'bg-success/10 text-success border-success/20';
    case 'REJECTED':
      return 'bg-danger/10 text-danger border-danger/20';
    case 'ON_HOLD':
      return 'bg-warning/10 text-warning border-warning/20';
    case 'SENT_TO_HO':
      return 'bg-info/10 text-info border-info/20';
    case 'HO_INTERVIEW_INTIMATION':
      return 'bg-info/10 text-info border-info/20';
    default:
      return 'bg-muted text-text-secondary border-border';
  }
}

const SOURCE_LABELS: Record<string, string> = {
  WALK_IN: 'Walk-in',
  INDEED: 'Indeed',
  NAUKRI: 'Naukri',
  REFERRAL: 'Referral',
  CAMPUS: 'Campus',
  REJOINING: 'Rejoining',
  LINKEDIN: 'LinkedIn',
  OTHER: 'Other',
};

export function formatSource(source: string | undefined | null): string {
  if (!source) return 'Direct';
  return SOURCE_LABELS[source.toUpperCase()] ?? source.replace(/_/g, ' ');
}

export type CandidateQueue =
  | 'NEEDS_ACTION'
  | 'WAITING_FOR_CANDIDATE'
  | 'WAITING_FOR_HO'
  | 'READY_FOR_OFFER'
  | 'ON_HOLD'
  | 'STALLED';

export const QUEUE_DEFINITIONS: Array<{ key: CandidateQueue; label: string }> = [
  { key: 'NEEDS_ACTION', label: 'Needs my action' },
  { key: 'WAITING_FOR_CANDIDATE', label: 'Waiting for candidate response' },
  { key: 'WAITING_FOR_HO', label: 'Waiting for Head Office' },
  { key: 'READY_FOR_OFFER', label: 'Ready for offer' },
  { key: 'ON_HOLD', label: 'On hold' },
  { key: 'STALLED', label: 'Stalled' },
];

export function isCandidateQueue(value: string | null): value is CandidateQueue {
  return QUEUE_DEFINITIONS.some(({ key }) => key === value);
}

export function matchesQueue(candidate: Candidate, queue: CandidateQueue): boolean {
  return getCandidateWorkState(candidate).queue_keys.includes(queue);
}

