import type { ReactNode } from 'react';
import { AnimatePresence, LayoutGroup, motion, useReducedMotion } from 'framer-motion';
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
    selected: 'border-red-300 bg-red-50 text-red-900',
    badge: 'bg-slate-100 text-slate-800',
    selectedBadge: 'bg-red-100 text-red-900',
    dot: 'bg-red-500',
    check: 'text-red-600',
    skeleton: 'bg-slate-200',
  },
  NEEDS_ACTION: {
    selected: 'border-orange-300 bg-orange-50 text-orange-900',
    badge: 'bg-slate-100 text-slate-800',
    selectedBadge: 'bg-orange-100 text-orange-900',
    dot: 'bg-orange-500',
    check: 'text-orange-600',
    skeleton: 'bg-slate-200',
  },
  WAITING_FOR_CANDIDATE: {
    selected: 'border-sky-300 bg-sky-50 text-sky-900',
    badge: 'bg-slate-100 text-slate-800',
    selectedBadge: 'bg-sky-100 text-sky-900',
    dot: 'bg-sky-500',
    check: 'text-sky-600',
    skeleton: 'bg-slate-200',
  },
  WAITING_FOR_HO: {
    selected: 'border-violet-300 bg-violet-50 text-violet-900',
    badge: 'bg-slate-100 text-slate-800',
    selectedBadge: 'bg-violet-100 text-violet-900',
    dot: 'bg-violet-500',
    check: 'text-violet-600',
    skeleton: 'bg-slate-200',
  },
  READY_FOR_OFFER: {
    selected: 'border-emerald-300 bg-emerald-50 text-emerald-900',
    badge: 'bg-slate-100 text-slate-800',
    selectedBadge: 'bg-emerald-100 text-emerald-900',
    dot: 'bg-emerald-500',
    check: 'text-emerald-600',
    skeleton: 'bg-slate-200',
  },
  ON_HOLD: {
    selected: 'border-amber-300 bg-amber-50 text-amber-900',
    badge: 'bg-slate-100 text-slate-800',
    selectedBadge: 'bg-amber-100 text-amber-900',
    dot: 'bg-amber-500',
    check: 'text-amber-600',
    skeleton: 'bg-slate-200',
  },
  STALLED: {
    selected: 'border-rose-300 bg-rose-50 text-rose-900',
    badge: 'bg-slate-100 text-slate-800',
    selectedBadge: 'bg-rose-100 text-rose-900',
    dot: 'bg-rose-500',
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
    <span className={cn('inline-block h-4 w-6 rounded animate-pulse', skeletonClass)} aria-hidden="true" />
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
  const reduceMotion = useReducedMotion();
  const overviewSelected = selectedQueue === '';
  const overviewTone = tones.OVERVIEW;
  const hasCounts = Boolean(counts && Object.keys(counts).length > 0);
  const overviewCount = counts['OVERVIEW'] ?? totalCandidates ?? candidates.length;
  const showSkeleton = isLoading && !hasCounts;

  const pillSpring = reduceMotion
    ? { duration: 0.01 }
    : { type: 'spring' as const, stiffness: 420, damping: 34, mass: 0.8 };

  return (
    <section aria-labelledby="work-queue-heading" className="space-y-2">
      <h2 id="work-queue-heading" className="sr-only">Work queues</h2>
      {actions && (
        <div className="flex flex-wrap items-center justify-end gap-2 px-1">
          {actions}
        </div>
      )}
      <LayoutGroup id="work-queue-summary">
        <div className="flex flex-wrap items-center justify-center gap-1.5" role="group" aria-label="Candidate work queues">
          <motion.button
            type="button"
            whileTap={reduceMotion ? undefined : { scale: 0.97 }}
            aria-pressed={overviewSelected}
            onClick={() => onQueueChange('')}
            className={cn(
              'relative inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/25 cursor-pointer',
              overviewSelected
                ? 'border-transparent text-red-900 font-semibold'
                : 'border-slate-200/90 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900'
            )}
          >
            {overviewSelected && (
              <motion.span
                layoutId="workQueueActivePill"
                transition={pillSpring}
                className={cn('absolute inset-0 rounded-lg border', overviewTone.selected)}
                aria-hidden="true"
              />
            )}
            <span className="relative z-10 inline-flex items-center gap-2">
              <span className={cn('h-2 w-2 rounded-full shrink-0', overviewTone.dot)} aria-hidden="true" />
              <span>All candidates</span>
              {showSkeleton ? (
                <CountSkeleton skeletonClass={overviewTone.skeleton} />
              ) : (
                <span
                  className={cn(
                    'rounded px-1.5 py-0.5 text-[11px] font-bold tabular-nums leading-none transition-colors duration-150',
                    overviewSelected ? overviewTone.selectedBadge : overviewTone.badge
                  )}
                >
                  {overviewCount}
                </span>
              )}
              <AnimatePresence mode="popLayout" initial={false}>
                {overviewSelected && !showSkeleton && (
                  <motion.span
                    key="check-overview"
                    initial={reduceMotion ? false : { opacity: 0, scale: 0.7 }}
                    animate={{ opacity: 1, scale: 1 }}
                    exit={{ opacity: 0, scale: 0.7 }}
                    transition={{ duration: 0.16 }}
                    className="inline-flex shrink-0"
                  >
                    <CheckCircle2 className={cn('h-3.5 w-3.5 shrink-0', overviewTone.check)} aria-hidden="true" />
                  </motion.span>
                )}
              </AnimatePresence>
            </span>
          </motion.button>

          {QUEUE_DEFINITIONS.map(({ key, label }) => {
            const tone = tones[key];
            const hasKey = counts[key] !== undefined;
            const count = hasKey
              ? counts[key]
              : candidates.filter((candidate) => matchesQueue(candidate, key)).length;
            const selected = selectedQueue === key;
            const displayLabel = SHORT_LABELS[key] ?? label;
            return (
              <motion.button
                key={key}
                type="button"
                whileTap={reduceMotion ? undefined : { scale: 0.97 }}
                aria-pressed={selected}
                aria-label={`${label}: ${showSkeleton ? 'loading' : count} candidates`}
                onClick={() => onQueueChange(key)}
                className={cn(
                  'relative inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/25 cursor-pointer',
                  selected
                    ? 'border-transparent font-semibold'
                    : 'border-slate-200/90 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900'
                )}
              >
                {selected && (
                  <motion.span
                    layoutId="workQueueActivePill"
                    transition={pillSpring}
                    className={cn('absolute inset-0 rounded-lg border', tone.selected)}
                    aria-hidden="true"
                  />
                )}
                <span className={cn('relative z-10 inline-flex items-center gap-2', selected && tone.selected.split(' ').find((c) => c.startsWith('text-')))}>
                  <span className={cn('h-2 w-2 rounded-full shrink-0', tone.dot)} aria-hidden="true" />
                  <span>{displayLabel}</span>
                  {showSkeleton ? (
                    <CountSkeleton skeletonClass={tone.skeleton} />
                  ) : (
                    <span
                      className={cn(
                        'rounded px-1.5 py-0.5 text-[11px] font-bold tabular-nums leading-none transition-colors duration-150',
                        selected ? tone.selectedBadge : tone.badge
                      )}
                    >
                      {count}
                    </span>
                  )}
                  <AnimatePresence mode="popLayout" initial={false}>
                    {selected && !showSkeleton && (
                      <motion.span
                        key={`check-${key}`}
                        initial={reduceMotion ? false : { opacity: 0, scale: 0.7 }}
                        animate={{ opacity: 1, scale: 1 }}
                        exit={{ opacity: 0, scale: 0.7 }}
                        transition={{ duration: 0.16 }}
                        className="inline-flex shrink-0"
                      >
                        <CheckCircle2 className={cn('h-3.5 w-3.5 shrink-0', tone.check)} aria-hidden="true" />
                      </motion.span>
                    )}
                  </AnimatePresence>
                </span>
              </motion.button>
            );
          })}
        </div>
      </LayoutGroup>
    </section>
  );
}
