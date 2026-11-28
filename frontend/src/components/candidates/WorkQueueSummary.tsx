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
    base: 'border-red-200/75 bg-red-50/45 text-red-900/85 hover:border-red-300/85 hover:bg-red-50/85 hover:text-red-950',
    selected: 'border-red-300 bg-red-100/85 text-red-950 shadow-2xs',
    badge: 'bg-red-100/75 text-red-800',
    selectedBadge: 'bg-red-200/80 text-red-950',
    dot: 'bg-red-500',
    check: 'text-red-600',
    skeleton: 'bg-red-200/70',
  },
  NEEDS_ACTION: {
    base: 'border-orange-200/75 bg-orange-50/45 text-orange-900/85 hover:border-orange-300/85 hover:bg-orange-50/85 hover:text-orange-950',
    selected: 'border-orange-300 bg-orange-100/85 text-orange-950 shadow-2xs',
    badge: 'bg-orange-100/75 text-orange-800',
    selectedBadge: 'bg-orange-200/80 text-orange-950',
    dot: 'bg-orange-500',
    check: 'text-orange-600',
    skeleton: 'bg-orange-200/70',
  },
  WAITING_FOR_CANDIDATE: {
    base: 'border-sky-200/75 bg-sky-50/45 text-sky-900/85 hover:border-sky-300/85 hover:bg-sky-50/85 hover:text-sky-950',
    selected: 'border-sky-300 bg-sky-100/85 text-sky-950 shadow-2xs',
    badge: 'bg-sky-100/75 text-sky-800',
    selectedBadge: 'bg-sky-200/80 text-sky-950',
    dot: 'bg-sky-500',
    check: 'text-sky-600',
    skeleton: 'bg-sky-200/70',
  },
  WAITING_FOR_HO: {
    base: 'border-violet-200/75 bg-violet-50/45 text-violet-900/85 hover:border-violet-300/85 hover:bg-violet-50/85 hover:text-violet-950',
    selected: 'border-violet-300 bg-violet-100/85 text-violet-950 shadow-2xs',
    badge: 'bg-violet-100/75 text-violet-800',
    selectedBadge: 'bg-violet-200/80 text-violet-950',
    dot: 'bg-violet-500',
    check: 'text-violet-600',
    skeleton: 'bg-violet-200/70',
  },
  READY_FOR_OFFER: {
    base: 'border-emerald-200/75 bg-emerald-50/45 text-emerald-900/85 hover:border-emerald-300/85 hover:bg-emerald-50/85 hover:text-emerald-950',
    selected: 'border-emerald-300 bg-emerald-100/85 text-emerald-950 shadow-2xs',
    badge: 'bg-emerald-100/75 text-emerald-800',
    selectedBadge: 'bg-emerald-200/80 text-emerald-950',
    dot: 'bg-emerald-500',
    check: 'text-emerald-600',
    skeleton: 'bg-emerald-200/70',
  },
  ON_HOLD: {
    base: 'border-amber-200/75 bg-amber-50/45 text-amber-900/85 hover:border-amber-300/85 hover:bg-amber-50/85 hover:text-amber-950',
    selected: 'border-amber-300 bg-amber-100/85 text-amber-950 shadow-2xs',
    badge: 'bg-amber-100/75 text-amber-800',
    selectedBadge: 'bg-amber-200/80 text-amber-950',
    dot: 'bg-amber-500',
    check: 'text-amber-600',
    skeleton: 'bg-amber-200/70',
  },
  STALLED: {
    base: 'border-rose-200/75 bg-rose-50/45 text-rose-900/85 hover:border-rose-300/85 hover:bg-rose-50/85 hover:text-rose-950',
    selected: 'border-rose-300 bg-rose-100/85 text-rose-950 shadow-2xs',
    badge: 'bg-rose-100/75 text-rose-800',
    selectedBadge: 'bg-rose-200/80 text-rose-950',
    dot: 'bg-rose-500',
    check: 'text-rose-600',
    skeleton: 'bg-rose-200/70',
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
    <section aria-labelledby="work-queue-heading" className="mx-auto w-full max-w-4xl space-y-2.5">
      <h2 id="work-queue-heading" className="sr-only">Work queues</h2>
      {actions && (
        <div className="flex flex-wrap items-center justify-end gap-2 px-1">
          {actions}
        </div>
      )}
      <LayoutGroup id="work-queue-summary">
        <div className="flex flex-wrap items-center justify-center gap-2" role="group" aria-label="Candidate work queues">
          <motion.button
            type="button"
            whileTap={reduceMotion ? undefined : { scale: 0.97 }}
            aria-pressed={overviewSelected}
            onClick={() => onQueueChange('')}
            className={cn(
              'relative inline-flex items-center gap-2.5 rounded-xl border px-3.5 py-2 text-[13px] font-medium transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/25 cursor-pointer',
              overviewSelected
                ? 'border-transparent text-red-950 font-semibold'
                : overviewTone.base
            )}
          >
            {overviewSelected && (
              <motion.span
                layoutId="workQueueActivePill"
                transition={pillSpring}
                className={cn('absolute inset-0 rounded-xl border', overviewTone.selected)}
                aria-hidden="true"
              />
            )}
            <span className="relative z-10 inline-flex items-center gap-2.5">
              <span className={cn('h-2.5 w-2.5 rounded-full shrink-0', overviewTone.dot)} aria-hidden="true" />
              <span>All candidates</span>
              {showSkeleton ? (
                <CountSkeleton skeletonClass={overviewTone.skeleton} />
              ) : (
                <span
                  className={cn(
                    'rounded-md px-2 py-0.5 text-xs font-bold tabular-nums leading-none transition-colors duration-150',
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
                    <CheckCircle2 className={cn('h-4 w-4 shrink-0', overviewTone.check)} aria-hidden="true" />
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
                  'relative inline-flex items-center gap-2.5 rounded-xl border px-3.5 py-2 text-[13px] font-medium transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/25 cursor-pointer',
                  selected
                    ? 'border-transparent font-semibold'
                    : tone.base
                )}
              >
                {selected && (
                  <motion.span
                    layoutId="workQueueActivePill"
                    transition={pillSpring}
                    className={cn('absolute inset-0 rounded-xl border', tone.selected)}
                    aria-hidden="true"
                  />
                )}
                <span className={cn('relative z-10 inline-flex items-center gap-2.5', selected && tone.selected.split(' ').find((c) => c.startsWith('text-')))}>
                  <span className={cn('h-2.5 w-2.5 rounded-full shrink-0', tone.dot)} aria-hidden="true" />
                  <span>{displayLabel}</span>
                  {showSkeleton ? (
                    <CountSkeleton skeletonClass={tone.skeleton} />
                  ) : (
                    <span
                      className={cn(
                        'rounded-md px-2 py-0.5 text-xs font-bold tabular-nums leading-none transition-colors duration-150',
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
                        <CheckCircle2 className={cn('h-4 w-4 shrink-0', tone.check)} aria-hidden="true" />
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
