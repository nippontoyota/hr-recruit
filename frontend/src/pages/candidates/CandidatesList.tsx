import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import { PageHeader } from '../../components/layout/PageHeader';
import { Button, Modal, LoadingSpinner, EmptyState, Badge } from '../../components/ui';
import { Plus, RefreshCw, Trash, Play, Users, ArrowDown, ArrowUp } from 'lucide-react';
import { useAuth } from '../../auth';
import { deleteCandidate, unholdCandidate } from '../../api/candidates';
import { formatSource, getStagePillClass, stageLabel, isCandidateQueue, type CandidateQueue } from '../../lib/stages';
import type { Candidate } from '../../types';
import { HO_POST_SEND_STAGES } from '../../types';
import { AddCandidateForm } from '../../components/candidates/AddCandidateForm';
import { ResumeButton } from '../../components/candidates/ResumeButton';
import { SalarySheetUpload } from '../../components/candidates/SalarySheetUpload';
import { RecentOpeningsCard } from '../../components/candidates/RecentOpeningsCard';
import { CandidateFilters, type StageFilterOption } from '../../components/candidates/CandidateFilters';
import { WorkQueueSummary } from '../../components/candidates/WorkQueueSummary';
import { cn, extractError } from '../../lib/utils';
import { formatDateDmy } from '../../lib/dateTime';
import { getCandidateWorkState } from '../../lib/candidateWork';
import { useCandidatesList } from '../../hooks/api/useCandidates';
import { toast } from 'sonner';
import { cycleSort, type CandidateSortField } from '../../lib/candidateListQuery';
import { formatBranchName } from '../../lib/branding';
import { prefetchRoute } from '../../lib/routePrefetch';

const BRANCH_STAGE_FILTERS: StageFilterOption[] = [
  {
    value: 'CALL_LETTER',
    label: 'Initial Review',
    stages: ['CALL_LETTER'],
    dotClass: 'bg-slate-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50',
    activeClass: 'border-slate-300 bg-slate-100 text-slate-800',
  },
  {
    value: 'BRANCH_EVAL',
    label: 'Interviews & Tests',
    stages: ['INTERVIEWS', 'TEST', 'BACKGROUND_VERIFICATION', 'APPLICATION'],
    dotClass: 'bg-indigo-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-indigo-200 hover:bg-indigo-50/60',
    activeClass: 'border-indigo-300 bg-indigo-50 text-indigo-800',
  },
  {
    value: 'SENT_TO_HO_ALL',
    label: 'Sent to HO',
    stages: ['SENT_TO_HO', 'HO_INTERVIEW_INTIMATION', 'HO_INTERVIEWS', 'CSS', 'SALARY_DETAILS', 'FINAL_APPROVAL', 'OFFER_RESPONSE'],
    dotClass: 'bg-blue-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-blue-50/60',
    activeClass: 'border-blue-300 bg-blue-50 text-blue-800',
  },
  {
    value: 'HIRED',
    label: 'Hired',
    stages: ['HIRED'],
    dotClass: 'bg-emerald-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-emerald-200 hover:bg-emerald-50/60',
    activeClass: 'border-emerald-300 bg-emerald-50 text-emerald-800',
  },
  {
    value: 'ON_HOLD',
    label: 'On Hold',
    stages: ['ON_HOLD'],
    dotClass: 'bg-amber-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-amber-200 hover:bg-amber-50/60',
    activeClass: 'border-amber-300 bg-amber-50 text-amber-800',
  },
  {
    value: 'REJECTED',
    label: 'Rejected',
    stages: ['REJECTED'],
    dotClass: 'bg-rose-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-rose-200 hover:bg-rose-50/60',
    activeClass: 'border-rose-300 bg-rose-50 text-rose-800',
  },
];

const HO_STAGE_FILTERS: StageFilterOption[] = [
  {
    value: 'SENT_TO_HO',
    label: 'New Arrivals',
    stages: ['SENT_TO_HO'],
    dotClass: 'bg-blue-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-blue-50/60',
    activeClass: 'border-blue-300 bg-blue-50 text-blue-800',
  },
  {
    value: 'HO_INTERVIEWS_ALL',
    label: 'HO Interviews',
    stages: ['HO_INTERVIEW_INTIMATION', 'HO_INTERVIEWS'],
    dotClass: 'bg-violet-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-violet-200 hover:bg-violet-50/60',
    activeClass: 'border-violet-300 bg-violet-50 text-violet-800',
  },
  {
    value: 'SALARY_OFFER_ALL',
    label: 'Salary & Offer',
    stages: ['CSS', 'SALARY_DETAILS', 'FINAL_APPROVAL', 'OFFER_RESPONSE'],
    dotClass: 'bg-orange-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-orange-200 hover:bg-orange-50/60',
    activeClass: 'border-orange-300 bg-orange-50 text-orange-800',
  },
  {
    value: 'HIRED',
    label: 'Hired',
    stages: ['HIRED'],
    dotClass: 'bg-emerald-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-emerald-200 hover:bg-emerald-50/60',
    activeClass: 'border-emerald-300 bg-emerald-50 text-emerald-800',
  },
  {
    value: 'ON_HOLD',
    label: 'On Hold',
    stages: ['ON_HOLD'],
    dotClass: 'bg-amber-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-amber-200 hover:bg-amber-50/60',
    activeClass: 'border-amber-300 bg-amber-50 text-amber-800',
  },
  {
    value: 'REJECTED',
    label: 'Rejected',
    stages: ['REJECTED'],
    dotClass: 'bg-rose-500',
    chipClass: 'border-slate-200 bg-white text-slate-700 hover:border-rose-200 hover:bg-rose-50/60',
    activeClass: 'border-rose-300 bg-rose-50 text-rose-800',
  },
];

function CandidatesTableSkeleton() {
  return (
    <div className="page-card rounded-none overflow-hidden" aria-hidden="true">
      <div className="divide-y divide-border">
        {Array.from({ length: 8 }).map((_, index) => (
          <div key={index} className="flex items-center gap-4 px-4 py-3.5">
            <div className="skeleton h-4 w-4" />
            <div className="skeleton h-4 w-40" />
            <div className="skeleton hidden h-4 w-28 sm:block" />
            <div className="skeleton h-5 w-24" />
            <div className="skeleton ml-auto h-4 w-16" />
          </div>
        ))}
      </div>
    </div>
  );
}

function HeaderSort({ label, field, query, onSort }: { label: string; field: CandidateSortField; query: { sortBy: string; sortDirection: 'asc' | 'desc' }; onSort: () => void }) {
  const active = query.sortBy === field;
  return <button type="button" onClick={(event) => { event.stopPropagation(); onSort(); }} className="inline-flex items-center gap-1 font-bold hover:text-primary cursor-pointer" aria-label={`Sort by ${label}`} aria-sort={active ? (query.sortDirection === 'asc' ? 'ascending' : 'descending') : 'none'}>
    {label}{active && (query.sortDirection === 'asc' ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
  </button>;
}


export default function CandidatesList() {
  const navigate = useNavigate();
  const reduceMotion = useReducedMotion();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedQueue: CandidateQueue | '' = isCandidateQueue(searchParams.get('queue')) ? searchParams.get('queue') as CandidateQueue : '';
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';
  const isHoHr = user?.role === 'HO_HR';
  const isApprover = user?.role === 'APPROVER';
  const canRegister = user?.role === 'LOCAL_HR';
  // const canExport = user?.role === 'HO_HR' || user?.role === 'ADMIN';
  const canUploadSalary = isHoHr;
  const canDelete = ['ADMIN', 'HO_HR', 'LOCAL_HR'].includes(user?.role as string);
  const isLocalHrLocked = (c: Candidate) =>
    user?.role === 'LOCAL_HR' && (HO_POST_SEND_STAGES.includes(c.current_stage) || !!c.handed_over_to_ho);

  // Data & Filters from hook
  const {
    candidates,
    totalCount,
    queueCounts,
    loading,
    queuesLoading,
    refreshing,
    loadError,
    page,
    setPage,
    searchQuery,
    setSearchQuery,
    stageFilter,
    setStageFilter,
    advancedQuery,
    setAdvancedQuery,
    sortVisibleCandidates,
    activeFilterCount,
    limit,
    refetch: fetchCandidatesList
  } = useCandidatesList(1, 50, isApprover ? { approverStatuses: ['PENDING'] } : undefined);

  const [resumingId, setResumingId] = useState<string | null>(null);

  // Single delete
  const [candidateToDelete, setCandidateToDelete] = useState<Candidate | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // Add form
  const [isAddOpen, setIsAddOpen] = useState(false);
  // const [isExporting, setIsExporting] = useState(false);

  const handleSort = (field: CandidateSortField) => {
    const nextQuery = cycleSort(advancedQuery, field);
    sortVisibleCandidates(nextQuery.sortBy, nextQuery.sortDirection);
    setAdvancedQuery(nextQuery);
    setPage(1);
  };

  /*
  const handleExcelExport = async () => {
    setIsExporting(true);
    try {
      const blob = await downloadCandidatesExcel({
        ...advancedQuery,
        search: searchQuery,
        stages: stageFilter ? [stageFilter] : advancedQuery.stages,
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${getBrandConfig(user?.brand).name.toLowerCase().replace(/\s+/g, '-')}-candidates.xlsx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      toast.success('Candidate Excel downloaded');
    } catch (error) {
      toast.error(extractError(error, 'Could not download candidates Excel'));
    } finally {
      setIsExporting(false);
    }
  };
  */

  useEffect(() => {
    setAdvancedQuery((prev) => {
      if (prev.queue === selectedQueue) return prev;
      return { ...prev, queue: selectedQueue };
    });
    setPage(1);
  }, [selectedQueue]);

  function setQueue(queue: CandidateQueue | '') {
    const next = new URLSearchParams(searchParams);
    if (queue) next.set('queue', queue);
    else next.delete('queue');
    setSearchParams(next);
  }

  // The backend filters and paginates across all candidates in the system.
  const filteredCandidates = useMemo(
    () => {
      if (advancedQuery.nextActions.length === 0) return candidates;
      return candidates.filter((candidate) => {
        // The list request omits workflow metadata for faster first paint.
        // Keep rows visible until that metadata arrives, then apply the
        // selected action locally while the server result is refreshing.
        if (!candidate.work_state) return true;
        return advancedQuery.nextActions.includes(getCandidateWorkState(candidate).next_action);
      });
    },
    [candidates, advancedQuery.nextActions]
  );

  // Single delete
  const handleDeleteCandidate = async () => {
    if (!candidateToDelete) return;
    setIsDeleting(true);
    try {
      await deleteCandidate(candidateToDelete.id);
      setCandidateToDelete(null);
      await fetchCandidatesList();
      toast.success('Candidate deleted successfully');
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Failed to delete candidate.');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleUnhold = async (candidate: Candidate, e: React.MouseEvent) => {
    e.stopPropagation();
    setResumingId(candidate.id);
    try {
      await unholdCandidate(candidate.id, 'Resumed from candidates list');
      toast.success(`${candidate.full_name} resumed to previous stage`);
      await fetchCandidatesList();
    } catch (err: any) {
      toast.error(extractError(err, 'Failed to resume candidate'));
    } finally {
      setResumingId(null);
    }
  };


  const activeApproverFilter = (advancedQuery.approverStatuses?.[0] as 'PENDING' | 'APPROVED' | undefined) ?? '';
  const filtersActive = Boolean(
    searchQuery || stageFilter || selectedQueue || activeFilterCount || (!isApprover && (advancedQuery.approverStatuses?.length ?? 0) > 0),
  );
  const setApproverFilter = (status: 'PENDING' | 'APPROVED' | '') => {
    setAdvancedQuery((prev) => ({
      ...prev,
      approverStatuses: status ? [status] : [],
    }));
    setPage(1);
  };
  const showEmptyRoster = !loading && !loadError && candidates.length === 0 && !filtersActive;
  const noMatches = !loading && !loadError && candidates.length > 0 && filteredCandidates.length === 0;
  const hasOnHoldWithResume = filteredCandidates.some(
    (c) => c.current_stage === 'ON_HOLD' && !isLocalHrLocked(c) && c.has_resume
  );
  const pendingCasesCount = queueCounts['NEW_HO_CASES'];
  const showPendingBadge = pendingCasesCount !== undefined;
  const hasPendingCases = (pendingCasesCount ?? 0) > 0;
  const isPendingCasesActive = stageFilter === 'SENT_TO_HO';

  const stageOptions = isApprover
    ? []
    : user?.role === 'HO_HR' || user?.role === 'ADMIN'
      ? HO_STAGE_FILTERS
      : BRANCH_STAGE_FILTERS;
  const activeStages = stageFilter ? [stageFilter] : advancedQuery.stages;
  const selectedStageOption = stageOptions.find(
    (opt) => opt.stages.length === activeStages.length && opt.stages.every((stage, idx) => stage === activeStages[idx])
  );

  const handleStageSelect = (option: StageFilterOption | null) => {
    if (!option) {
      setStageFilter('');
      setAdvancedQuery((previous) => ({ ...previous, stages: [] }));
    } else if (option.stages.length === 1) {
      setAdvancedQuery((previous) => ({ ...previous, stages: [] }));
      setStageFilter(option.stages[0]);
    } else {
      setStageFilter('');
      setAdvancedQuery((previous) => ({ ...previous, stages: option.stages }));
    }
    setPage(1);
  };

  return (
    <>
      {isAdmin && <PageHeader title="Candidates" />}
      {isApprover && (
        <PageHeader
          title="Approvals"
          description="Candidates sent by Head Office HR for your review and final approval."
        />
      )}

      <div className="space-y-5 pb-8">
          {!isApprover && <RecentOpeningsCard />}

          {isApprover ? (
            <div className="flex flex-wrap items-center gap-2">
              {([
                { value: 'PENDING' as const, label: 'Waiting for Approval', count: queueCounts['APPROVAL_PENDING'] },
                { value: 'APPROVED' as const, label: 'Approved', count: queueCounts['APPROVAL_APPROVED'] },
                { value: '' as const, label: 'All Sent', count: queueCounts['OVERVIEW'] },
              ]).map((tab) => {
                const active = activeApproverFilter === tab.value;
                return (
                  <button
                    key={tab.value || 'ALL'}
                    type="button"
                    onClick={() => setApproverFilter(tab.value)}
                    className={cn(
                      'inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs sm:text-sm font-semibold transition-all cursor-pointer',
                      active
                        ? tab.value === 'APPROVED'
                          ? 'border-emerald-300 bg-emerald-100/80 text-emerald-950 shadow-2xs'
                          : tab.value === 'PENDING'
                            ? 'border-amber-300 bg-amber-100/80 text-amber-950 shadow-2xs'
                            : 'border-slate-300 bg-slate-100 text-slate-900 shadow-2xs'
                        : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
                    )}
                  >
                    <span>{tab.label}</span>
                    {tab.count !== undefined && (
                      <span className="rounded-md bg-black/5 px-1.5 py-0.5 text-[11px] font-bold tabular-nums">
                        {tab.count}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          ) : (
            <WorkQueueSummary
              counts={queueCounts}
              totalCandidates={queueCounts['OVERVIEW'] ?? totalCount}
              candidates={candidates}
              selectedQueue={selectedQueue}
              onQueueChange={setQueue}
              isLoading={loading || queuesLoading}
            />
          )}
          <CandidateFilters
            searchQuery={searchQuery}
            onSearchChange={(value) => { setSearchQuery(value); setPage(1); }}
            selectedStageValue={selectedStageOption?.value ?? ''}
            onStageSelect={handleStageSelect}
            stageOptions={stageOptions}
            searchPlaceholder={
              user?.role === 'HO_HR' || user?.role === 'ADMIN'
                ? 'Search name, ID, branch, phone...'
                : 'Search name, ID, phone, position...'
            }
            leadingActions={
              canUploadSalary ? (
                <>
                  <SalarySheetUpload
                    onDone={() => void fetchCandidatesList()}
                    className="h-9 min-h-9 rounded-xl"
                  />
                  {/* {canExport && (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => void handleExcelExport()}
                      disabled={isExporting}
                      className="h-11 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white border-0 shadow-xs cursor-pointer"
                    >
                      <Download className="w-4 h-4 mr-1.5 text-white" />
                      {isExporting ? 'Preparing…' : 'Download Candidate List'}
                    </Button>
                  )} */}
                </>
              ) : undefined
            }
            action={
              canRegister ? (
                <button
                  type="button"
                  onClick={() => setIsAddOpen(true)}
                  className="inline-flex h-9 w-full sm:w-auto shrink-0 items-center justify-center rounded-lg bg-emerald-600 px-3.5 text-sm font-semibold text-white shadow-xs transition-colors hover:bg-emerald-700 active:scale-[0.98] cursor-pointer"
                >
                  Add candidate
                </button>
              ) : isHoHr ? (
                <button
                  type="button"
                  aria-pressed={isPendingCasesActive}
                  onClick={() => {
                    setAdvancedQuery((previous) => ({ ...previous, stages: [] }));
                    if (!isPendingCasesActive && selectedQueue) setQueue('');
                    setStageFilter((prev) => (prev === 'SENT_TO_HO' ? '' : 'SENT_TO_HO'));
                    setPage(1);
                  }}
                  className={cn(
                    'inline-flex h-9 w-full sm:w-auto shrink-0 items-center justify-center gap-2 rounded-xl border px-3 text-xs sm:text-sm font-semibold transition-all duration-150 whitespace-nowrap cursor-pointer focus:outline-none',
                    isPendingCasesActive
                      ? 'border-amber-600 bg-amber-600 text-white shadow-xs'
                      : hasPendingCases
                        ? 'border-amber-200 bg-amber-50/85 text-amber-900 hover:border-amber-300 hover:bg-amber-100/80 shadow-2xs'
                        : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50'
                  )}
                >
                  <span className="relative flex h-2.5 w-2.5 shrink-0 items-center justify-center" aria-hidden="true">
                    {hasPendingCases && (
                      <span
                        className={cn(
                          'absolute inline-flex h-full w-full rounded-full motion-safe:animate-ping opacity-75',
                          isPendingCasesActive ? 'bg-white' : 'bg-amber-500'
                        )}
                      />
                    )}
                    <span
                      className={cn(
                        'relative inline-flex h-2 w-2 rounded-full',
                        isPendingCasesActive
                          ? 'bg-white'
                          : hasPendingCases
                            ? 'bg-amber-500'
                            : 'bg-slate-300'
                      )}
                    />
                  </span>
                  <span>
                    Pending Cases
                    {showPendingBadge && (
                      <span className="ml-1 tabular-nums font-bold">({pendingCasesCount})</span>
                    )}
                  </span>
                </button>
              ) : undefined
            }
          />
          <div className="sr-only" aria-live="polite">{loading ? 'Loading candidates.' : `${filteredCandidates.length} candidates available.`}</div>

          {loading && candidates.length === 0 ? (
            <div role="status" aria-label="Loading candidates">
              <CandidatesTableSkeleton />
              <span className="sr-only">Loading candidates</span>
            </div>
          ) : loadError && candidates.length === 0 ? (
            <div className="py-12">
              <EmptyState
                title="Could not load candidates"
                description={loadError}
                icon={<RefreshCw className="w-8 h-8 opacity-50" />}
                action={
                  <Button onClick={() => void fetchCandidatesList()}>
                    <RefreshCw className="w-4 h-4 mr-2" /> Try again
                  </Button>
                }
              />
            </div>
          ) : showEmptyRoster ? (
            <div className="py-12">
              <EmptyState
                title={isApprover ? 'No candidates here' : 'No candidates yet'}
                description={
                  isApprover
                    ? activeApproverFilter === 'PENDING'
                      ? 'No candidates are currently waiting for your approval.'
                      : activeApproverFilter === 'APPROVED'
                        ? 'No candidates approved by you yet.'
                        : 'No candidates have been sent for your approval yet.'
                    : canRegister
                      ? 'No candidates have applied or been registered under your recruiter profile yet.'
                      : 'No Head Office candidates yet. Salary sheets apply after HO interviews.'
                }
                icon={<Users className="w-8 h-8 opacity-50" />}
                action={
                  canRegister ? (
                  <Button onClick={() => setIsAddOpen(true)}>
                    <Plus className="w-4 h-4 mr-2" /> Register candidate
                  </Button>
                  ) : undefined
                }
              />
            </div>
          ) : (
          <div className="page-card rounded-none border-slate-300 bg-white overflow-hidden" aria-busy={refreshing}>
            <div className="overflow-x-auto bg-white">
              <table className="data-table w-full bg-white text-center border-collapse whitespace-nowrap [&_th]:px-3 [&_th]:py-2 [&_th]:text-center [&_td]:px-3 [&_td]:py-1.5 [&_td]:text-center">
                <thead className="bg-slate-200/80 border-b border-slate-300 [&_th]:normal-case [&_th]:tracking-normal [&_th]:text-slate-900 [&_th]:font-bold [&_th]:text-[13px] [&_th]:border-slate-300">
                  <tr>
                    <th className="w-12 text-center">Sl. No.</th>
                    <th className="pl-4 text-left!"><HeaderSort label="Candidate" field="full_name" query={advancedQuery} onSort={() => handleSort('full_name')} /></th>
                    <th><HeaderSort label="Position" field="position_applied_for" query={advancedQuery} onSort={() => handleSort('position_applied_for')} /></th>
                    <th><HeaderSort label="Stage" field="current_stage" query={advancedQuery} onSort={() => handleSort('current_stage')} /></th>
                    <th>
                      {isApprover ? (
                        <span className="font-bold">Approval Status</span>
                      ) : (
                        <HeaderSort label="Offer response" field="offer_status" query={advancedQuery} onSort={() => handleSort('offer_status')} />
                      )}
                    </th>
                    <th><HeaderSort label="Branch" field="branch_location" query={advancedQuery} onSort={() => handleSort('branch_location')} /></th>
                    <th><HeaderSort label="Source" field="source" query={advancedQuery} onSort={() => handleSort('source')} /></th>
                    <th><HeaderSort label="Date added" field="created_at" query={advancedQuery} onSort={() => handleSort('created_at')} /></th>
                    <th className={cn('text-center', hasOnHoldWithResume ? 'w-36' : 'w-24')}>Actions</th>
                  </tr>
                </thead>
                <motion.tbody
                  key={`${selectedQueue || 'all'}-${selectedStageOption?.value || 'all'}`}
                  initial={reduceMotion ? false : { opacity: 0.3 }}
                  animate={{ opacity: refreshing ? 0.55 : 1 }}
                  transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
                  className="bg-white"
                >
                  {noMatches ? (
                    <tr>
                      <td colSpan={9} className="py-10 text-center text-sm text-muted-foreground">
                        No candidates match the selected search, stage, or queue. Try clearing a filter.
                      </td>
                    </tr>
                  ) : filteredCandidates.map((candidate, index) => {
                    const isOnHold = candidate.current_stage === 'ON_HOLD';
                    const showUnhold = isOnHold && !isLocalHrLocked(candidate);
                    const renderUnholdButton = (extraClass?: string) => (
                      <button
                        type="button"
                        className={cn(
                          'flex items-center justify-center p-1.5 text-amber-600 hover:text-amber-700 hover:bg-amber-50 transition-colors rounded-sm focus:outline-none cursor-pointer',
                          extraClass
                        )}
                        onClick={(e) => handleUnhold(candidate, e)}
                        disabled={resumingId === candidate.id}
                        title="Remove from hold"
                      >
                        {resumingId === candidate.id ? (
                          <LoadingSpinner size="sm" />
                        ) : (
                          <Play className="w-4 h-4 fill-current" strokeWidth={2} />
                        )}
                      </button>
                    );
                    const workState = getCandidateWorkState(candidate);
                    const serialNumber = (page - 1) * limit + index + 1;
                    return (
                      <tr
                        key={candidate.id}
                        onClick={(event) => {
                          if (event.button !== 0) return;
                          const href = `/candidates/${candidate.id}`;
                          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
                            window.open(href, '_blank', 'noopener,noreferrer');
                            return;
                          }
                          navigate(href);
                        }}
                        onAuxClick={(event) => {
                          if (event.button === 1) {
                            window.open(`/candidates/${candidate.id}`, '_blank', 'noopener,noreferrer');
                          }
                        }}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault();
                            navigate(`/candidates/${candidate.id}`);
                          }
                        }}
                        onMouseEnter={() => prefetchRoute('candidate-profile')}
                        tabIndex={0}
                        aria-label={`Open ${candidate.full_name} candidate profile`}
                        className={cn(
                          'group cursor-pointer border-b border-border bg-white transition-colors hover:bg-emerald-50/60 focus:outline-none focus-visible:bg-emerald-50/60 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary'
                        )}
                      >
                        <td className="w-12 text-center text-[13px] font-semibold text-slate-800 tabular-nums">
                          {serialNumber}
                        </td>

                        <td className="pl-4 text-left!">
                          <div className="flex flex-col items-start text-left">
                            <a
                              href={`/candidates/${candidate.id}`}
                              onMouseEnter={() => prefetchRoute('candidate-profile')}
                              onFocus={() => prefetchRoute('candidate-profile')}
                              onClick={(event) => {
                                event.stopPropagation();
                                if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                                event.preventDefault();
                                navigate(`/candidates/${candidate.id}`);
                              }}
                              className="text-sm font-semibold text-text-primary underline-offset-2 hover:underline focus:outline-none focus:ring-2 focus:ring-primary/30"
                            >
                              {candidate.full_name}
                            </a>
                            <span className="text-xs text-text-secondary">{candidate.candidate_id} · +91 {candidate.phone}</span>
                            <details className="mt-1 md:hidden">
                              <summary className="cursor-pointer text-xs font-medium text-primary">Work details</summary>
                              <div className="mt-2 space-y-1 whitespace-normal text-xs text-muted-foreground">
                                <p><span className="font-semibold text-text-secondary">Next:</span> {workState.next_action}</p>
                                <p><span className="font-semibold text-text-secondary">Stage age:</span> {workState.days_in_stage} day{workState.days_in_stage === 1 ? '' : 's'}</p>
                                {workState.blockers.length > 0 && <p><span className="font-semibold text-text-secondary">Blockers:</span> {workState.blockers.join(', ')}</p>}
                              </div>
                            </details>
                          </div>
                        </td>
                        <td
                          className="max-w-44 truncate text-[13.5px] text-text-secondary font-medium"
                          title={candidate.position_applied_for || candidate.experience || undefined}
                        >
                          {candidate.position_applied_for || candidate.experience || '-'}
                        </td>
                        <td>
                          <div className="flex flex-col items-center gap-0.5">
                            <Badge variant="outline" className={getStagePillClass(candidate.current_stage)}>
                              {stageLabel(candidate.current_stage)}
                            </Badge>
                            {!isApprover && (isHoHr || isAdmin) && candidate.approver_status === 'PENDING' && (
                              <span className="text-[10px] font-semibold text-amber-700 bg-amber-50 border border-amber-200 rounded px-1.5 py-0.5">
                                Jerry: Pending
                              </span>
                            )}
                            {!isApprover && (isHoHr || isAdmin) && candidate.approver_status === 'APPROVED' && (
                              <span className="text-[10px] font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded px-1.5 py-0.5">
                                Jerry: Approved
                              </span>
                            )}
                            {isLocalHrLocked(candidate) && candidate.current_stage !== 'SENT_TO_HO' && (
                              <span className="text-[11px] font-medium text-info">
                                Sent to HO
                              </span>
                            )}
                          </div>
                        </td>
                        <td>
                          {isApprover ? (
                            candidate.approver_status === 'APPROVED' ? (
                              <Badge variant="success">Approved</Badge>
                            ) : (
                              <Badge variant="warning">Waiting for Approval</Badge>
                            )
                          ) : candidate.offer_status === 'ACCEPTED' ? (
                            <Badge variant="success">Accepted</Badge>
                          ) : candidate.offer_status === 'DECLINED' ? (
                            <Badge variant="destructive">Rejected</Badge>
                          ) : candidate.offer_status === 'SENT' ? (
                            <Badge variant="warning">Pending</Badge>
                          ) : null}
                        </td>
                        <td className="text-[13.5px] text-text-secondary font-medium">
                          {formatBranchName(candidate.branch_location) || '-'}
                        </td>
                        <td
                          className="text-[13.5px] text-text-secondary font-medium"
                          title={candidate.source_reference || undefined}
                        >
                          {formatSource(candidate.source)}
                        </td>
                        <td className="text-[13px] text-muted-foreground font-medium">
                          {formatDateDmy(candidate.created_at)}
                        </td>
                        <td className={cn('text-center', hasOnHoldWithResume ? 'w-36' : 'w-24')}>
                          <div
                            className={cn(
                              'relative mx-auto flex items-center gap-1.5',
                              canDelete ? 'w-[62px] justify-between' : 'w-7 justify-center'
                            )}
                          >
                            {showUnhold && candidate.has_resume && renderUnholdButton('absolute right-[calc(100%+6px)] top-1/2 -translate-y-1/2')}
                            <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center">
                              {candidate.has_resume ? (
                                <ResumeButton
                                  candidateId={candidate.id}
                                  candidateName={candidate.full_name}
                                  hasResume={candidate.has_resume}
                                  variant="icon"
                                  allowReplace={!isApprover && !isLocalHrLocked(candidate)}
                                  onClick={(e) => e.stopPropagation()}
                                />
                              ) : showUnhold ? (
                                renderUnholdButton()
                              ) : null}
                            </span>
                            {canDelete && (
                              <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center">
                                {!isLocalHrLocked(candidate) && (
                                  <button
                                    type="button"
                                    className="p-1.5 text-red-600 hover:text-red-700 hover:bg-red-50 transition-colors rounded-sm focus:outline-none cursor-pointer"
                                    onClick={(e) => { e.stopPropagation(); setCandidateToDelete(candidate); }}
                                    title="Delete Candidate"
                                  >
                                    <Trash className="w-4 h-4" strokeWidth={2} />
                                  </button>
                                )}
                              </span>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </motion.tbody>
              </table>
            </div>
            <div className="flex items-center justify-between px-4 py-3 border-t border-border bg-white text-xs font-medium text-muted-foreground">
              <span>Showing {candidates.length === 0 ? 0 : (page - 1) * limit + 1} to {Math.min(page * limit, totalCount)} of {totalCount} candidates</span>
              <div className="flex items-center gap-4">
                <button
                  type="button"
                  disabled={page === 1}
                  onClick={() => setPage(p => p - 1)}
                  className="text-xs font-semibold text-slate-600 transition-colors hover:text-emerald-600 disabled:text-slate-300 disabled:hover:text-slate-300 disabled:cursor-not-allowed cursor-pointer focus:outline-none"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={page * limit >= totalCount}
                  onClick={() => setPage(p => p + 1)}
                  className="text-xs font-semibold text-slate-600 transition-colors hover:text-emerald-600 disabled:text-slate-300 disabled:hover:text-slate-300 disabled:cursor-not-allowed cursor-pointer focus:outline-none"
                >
                  Next
                </button>
              </div>
            </div>
          </div>
          )}
      </div>

      {/* ── Single delete modal ── */}
      <Modal
        isOpen={!!candidateToDelete}
        onClose={() => setCandidateToDelete(null)}
        title="Delete Candidate"
        size="sm"
      >
        <div className="p-6 space-y-4">
          <p className="text-sm text-text-secondary">
            This permanently deletes <strong>{candidateToDelete?.full_name}</strong>, their resume, activity history, and stage history. This cannot be undone. Use this only when the record must be removed rather than archived.
          </p>
          <div className="flex justify-end gap-3 pt-4 border-t border-border/40">
            <Button variant="ghost" onClick={() => setCandidateToDelete(null)} disabled={isDeleting}>
              Cancel
            </Button>
            <Button variant="danger" onClick={handleDeleteCandidate} isLoading={isDeleting}>
              Delete Candidate
            </Button>
          </div>
        </div>
      </Modal>

      <AddCandidateForm
        isOpen={isAddOpen}
        onClose={() => setIsAddOpen(false)}
        onSuccess={() => fetchCandidatesList()}
      />
    </>
  );
}
