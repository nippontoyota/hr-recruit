import type { ReactNode } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { cn } from '../../lib/utils';
import type { Candidate } from '../../types';

import { QUEUE_DEFINITIONS, type CandidateQueue, matchesQueue } from '../../lib/stages';

interface WorkQueueSummaryProps {
  counts?: Record<string, number>;
  totalCandidates?: number;
  candidates?: Candidate[];
  selectedQueue: CandidateQueue | '';
  onQueueChange: (queue: CandidateQueue | '') => void;
  isLoading?: boolean;
  actions?: ReactNode;
}

const tones = {
  OVERVIEW: {
    idle: 'border-slate-200/80 bg-white hover:border-transparent hover:bg-red-50/80',
    selected: 'border-transparent bg-red-100/75',
    dot: 'bg-red-500',
    label: 'text-slate-600 group-hover:text-red-900',
    selectedLabel: 'text-red-900 font-semibold',
    count: 'text-slate-900',
    check: 'text-red-600',
    skeleton: 'bg-slate-200',
  },
  NEEDS_ACTION: {
    idle: 'border-slate-200/80 bg-white hover:border-transparent hover:bg-orange-50/80',
    selected: 'border-transparent bg-orange-100/75',
    dot: 'bg-orange-500',
    label: 'text-slate-600 group-hover:text-orange-900',
    selectedLabel: 'text-orange-900 font-semibold',
    count: 'text-slate-900',
    check: 'text-orange-600',
    skeleton: 'bg-slate-200',
  },
  WAITING_FOR_CANDIDATE: {
    idle: 'border-slate-200/80 bg-white hover:border-transparent hover:bg-sky-50/80',
    selected: 'border-transparent bg-sky-100/75',
    dot: 'bg-sky-500',
    label: 'text-slate-600 group-hover:text-sky-900',
    selectedLabel: 'text-sky-900 font-semibold',
    count: 'text-slate-900',
    check: 'text-sky-600',
    skeleton: 'bg-slate-200',
  },
  WAITING_FOR_HO: {
    idle: 'border-slate-200/80 bg-white hover:border-transparent hover:bg-violet-50/80',
    selected: 'border-transparent bg-violet-100/75',
    dot: 'bg-violet-500',
    label: 'text-slate-600 group-hover:text-violet-900',
    selectedLabel: 'text-violet-900 font-semibold',
    count: 'text-slate-900',
    check: 'text-violet-600',
    skeleton: 'bg-slate-200',
  },
  READY_FOR_OFFER: {
    idle: 'border-slate-200/80 bg-white hover:border-transparent hover:bg-emerald-50/80',
    selected: 'border-transparent bg-emerald-100/75',
    dot: 'bg-emerald-500',
    label: 'text-slate-600 group-hover:text-emerald-900',
    selectedLabel: 'text-emerald-900 font-semibold',
    count: 'text-slate-900',
    check: 'text-emerald-600',
    skeleton: 'bg-slate-200',
  },
  ON_HOLD: {
    idle: 'border-slate-200/80 bg-white hover:border-transparent hover:bg-amber-50/80',
    selected: 'border-transparent bg-amber-100/75',
    dot: 'bg-amber-500',
    label: 'text-slate-600 group-hover:text-amber-900',
    selectedLabel: 'text-amber-900 font-semibold',
    count: 'text-slate-900',
    check: 'text-amber-600',
    skeleton: 'bg-slate-200',
  },
  STALLED: {
    idle: 'border-slate-200/80 bg-white hover:border-transparent hover:bg-rose-50/80',
    selected: 'border-transparent bg-rose-100/75',
    dot: 'bg-rose-500',
    label: 'text-slate-600 group-hover:text-rose-900',
    selectedLabel: 'text-rose-900 font-semibold',
    count: 'text-slate-900',
    check: 'text-rose-600',
    skeleton: 'bg-slate-200',
  },
} as const;

const SHORT_LABELS: Record<CandidateQueue, string> = {
  NEEDS_ACTION: 'Needs action',
  WAITING_FOR_CANDIDATE: 'Awaiting candidate',
  WAITING_FOR_HO: 'At Head Office',
  READY_FOR_OFFER: 'Ready for offer',
  ON_HOLD: 'On hold',
  STALLED: 'Stalled',
};

function CountSkeleton({ skeletonClass }: { skeletonClass: string }) {
  return (
    <span className={cn('h-5 w-8 rounded animate-pulse', skeletonClass)} aria-hidden="true" />
  );
}

export function WorkQueueSummary({
  counts = {},
  totalCandidates,
  candidates = [],
  selectedQueue,
  onQueueChange,
  isLoading = false,
  actions,
}: WorkQueueSummaryProps) {
  const overviewSelected = selectedQueue === '';
  const overviewTone = tones.OVERVIEW;
  const hasCounts = Boolean(counts && Object.keys(counts).length > 0);
  const overviewCount = counts['OVERVIEW'] ?? totalCandidates ?? candidates.length;
  const showSkeleton = isLoading && !hasCounts;

  return (
    <section aria-labelledby="work-queue-heading" className="space-y-2">
      <h2 id="work-queue-heading" className="sr-only">Work queues</h2>
      {actions && (
        <div className="flex flex-wrap items-center justify-end gap-2 px-1">
          {actions}
        </div>
      )}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-7" role="group" aria-label="Candidate work queues">
        <button
          type="button"
          aria-pressed={overviewSelected}
          onClick={() => onQueueChange('')}
          className={cn(
            'group flex min-h-15 flex-col justify-between rounded-xl border px-3 py-2.5 text-left transition-all duration-150 focus:outline-none focus-visible:outline-none cursor-pointer',
            overviewSelected ? overviewTone.selected : overviewTone.idle
          )}
        >
          <span className={cn('flex items-center gap-1.5 text-xs font-medium leading-tight truncate transition-colors', overviewSelected ? overviewTone.selectedLabel : overviewTone.label)}>
            <span className={cn('h-2 w-2 rounded-full shrink-0', overviewTone.dot)} aria-hidden="true" />
            All candidates
          </span>
          <span className={cn('mt-1 flex items-center justify-between gap-1 text-xl font-semibold tracking-tight tabular-nums', overviewTone.count)}>
            {showSkeleton ? (
              <CountSkeleton skeletonClass={overviewTone.skeleton} />
            ) : (
              overviewCount
            )}
            {overviewSelected && !showSkeleton && <CheckCircle2 className={cn('h-3.5 w-3.5 shrink-0', overviewTone.check)} aria-hidden="true" />}
          </span>
        </button>
        {QUEUE_DEFINITIONS.map(({ key, label }) => {
          const tone = tones[key];
          const hasKey = counts[key] !== undefined;
          const count = hasKey
            ? counts[key]
            : candidates.filter((candidate) => matchesQueue(candidate, key)).length;
          const selected = selectedQueue === key;
          const displayLabel = SHORT_LABELS[key] ?? label;
          return (
            <button
              key={key}
              type="button"
              aria-pressed={selected}
              aria-label={`${label}: ${showSkeleton ? 'loading' : count} candidates`}
              onClick={() => onQueueChange(key)}
              className={cn(
                'group flex min-h-15 flex-col justify-between rounded-xl border px-3 py-2.5 text-left transition-all duration-150 focus:outline-none focus-visible:outline-none cursor-pointer',
                selected ? tone.selected : tone.idle
              )}
            >
              <span className={cn('flex items-center gap-1.5 text-xs font-medium leading-tight truncate transition-colors', selected ? tone.selectedLabel : tone.label)}>
                <span className={cn('h-2 w-2 rounded-full shrink-0', tone.dot)} aria-hidden="true" />
                <span className="truncate">{displayLabel}</span>
              </span>
              <span className={cn('mt-1 flex items-center justify-between gap-1 text-xl font-semibold tracking-tight tabular-nums', tone.count)}>
                {showSkeleton ? (
                  <CountSkeleton skeletonClass={tone.skeleton} />
                ) : (
                  count
                )}
                {selected && !showSkeleton && <CheckCircle2 className={cn('h-3.5 w-3.5 shrink-0', tone.check)} aria-hidden="true" />}
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
