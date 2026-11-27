import { CheckCircle2, Circle, AlertCircle, Clock } from 'lucide-react';
import { cn } from '../../lib/utils';
import type { Candidate, Evaluation } from '../../types';
import { getCandidateWorkState } from '../../lib/candidateWork';

interface QueueItem {
  label: string;
  done: boolean;
  warning?: boolean;
  hint?: string;
}

interface WorkQueueProps {
  candidate: Candidate;
  evaluations: Evaluation[];
  className?: string;
}

export function WorkQueue({ candidate, evaluations, className }: WorkQueueProps) {
  const stage = candidate.current_stage;
  const workState = getCandidateWorkState(candidate);
  const isHOStage = [
    'SENT_TO_HO', 'HO_INTERVIEW_INTIMATION', 'HO_HR_INTERVIEW', 'HO_DEPT_INTERVIEW', 'HO_INTERVIEWS',
    'CSS', 'FINAL_APPROVAL', 'SALARY_DETAILS', 'OFFER_RESPONSE',
  ].includes(stage);

  if (!isHOStage) return null;

  const hoHrEval = evaluations.find(e => e.type === 'HQ_INTERVIEW_1');
  
  const bypassed = ['CSS', 'FINAL_APPROVAL', 'SALARY_DETAILS', 'OFFER_RESPONSE', 'HIRED'].includes(stage);
  const hrSelected = hoHrEval?.verdict === 'SELECTED' || (!hoHrEval?.verdict && bypassed);
  const hrDone = !!hoHrEval?.verdict || bypassed;
  const hrOnHold = hoHrEval?.verdict === 'ON_HOLD';

  const salaryUploaded = !!(candidate.salary_data && Object.keys(candidate.salary_data).length > 0);
  const blockers = (candidate.offer_blockers ?? []).filter((b) => b !== 'already offered');
  const offerReady = blockers.length === 0;
  const offerSent = candidate.offer_status === 'SENT' || candidate.offer_status === 'ACCEPTED';
  const offerResponseRecorded = candidate.offer_status === 'ACCEPTED' || candidate.offer_status === 'DECLINED';

  const items: QueueItem[] = [
    {
      label: 'HR Interview',
      done: hrSelected,
      warning: hrOnHold,
      hint: hrOnHold ? 'On hold' : hrDone && !hrSelected ? 'Not selected' : !hrDone ? 'Pending evaluation' : undefined,
    },
    {
      label: 'Salary Sheet',
      done: salaryUploaded,
      hint: salaryUploaded
        ? typeof candidate.salary_data?._uploaded_by === 'string'
          ? `Uploaded by ${String(candidate.salary_data._uploaded_by)}`
          : 'Uploaded'
        : 'Upload required (HO HR)',
    },
    {
      label: 'Ready for Offer',
      done: offerReady,
      hint: offerReady
        ? offerSent
          ? 'Offer sent'
          : 'All prerequisites met'
        : blockers.length
          ? `Missing: ${blockers.join(', ')}`
          : 'Requires HR ✓, Salary ✓',
    },
    {
      label: 'Offer response',
      done: offerResponseRecorded,
      warning: candidate.offer_status === 'DECLINED',
      hint: offerResponseRecorded
        ? candidate.offer_status === 'ACCEPTED' ? 'Accepted' : 'Rejected'
        : offerSent ? 'Waiting for response' : 'Not started',
    },
  ];

  const doneCount = items.filter(i => i.done).length;
  const total = items.length;

  return (
    <div className={cn('rounded-xl border border-slate-200/80 bg-slate-50/50 px-4 py-3 space-y-2', className)}>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-semibold text-slate-900">{workState.next_action}</span>
          <span className="text-slate-300" aria-hidden="true">·</span>
          <span className="text-slate-500">{workState.days_in_stage}d in stage</span>
          <span className="text-slate-300" aria-hidden="true">·</span>
          <span className="text-slate-500">{workState.responsible_team}</span>
        </div>
        <span className="inline-flex items-center gap-1 text-[11px] font-bold text-slate-500 tabular-nums">
          <Clock className="h-3.5 w-3.5 text-slate-400" />
          {doneCount}/{total} done
        </span>
      </div>

      {workState.blockers.length > 0 && (
        <p className="text-xs font-medium text-amber-700">
          Blockers: {workState.blockers.join(', ')}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 pt-0.5 text-xs">
        {items.map((item) => (
          <span
            key={item.label}
            title={item.hint}
            className={cn(
              'inline-flex items-center gap-1.5 font-medium',
              item.warning
                ? 'text-amber-700'
                : item.done
                  ? 'text-emerald-700'
                  : 'text-slate-500'
            )}
          >
            {item.warning ? (
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
            ) : item.done ? (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
            ) : (
              <Circle className="h-3.5 w-3.5 shrink-0 text-slate-300" />
            )}
            <span>{item.label}</span>
          </span>
        ))}
        {offerReady && !offerSent && (
          <span className="text-emerald-700 font-semibold">· Ready for Offer Letter</span>
        )}
        {offerSent && (
          <span className="text-sky-700 font-semibold">· Offer letter sent</span>
        )}
      </div>
    </div>
  );
}
